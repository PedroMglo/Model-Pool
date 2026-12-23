"""Opt-in one-hop expansion over exact mentions in authorized retrieval results."""

import math
import time

from .errors import PoolError
from .knowledge_contracts import Ranking
from .knowledge_evidence import eligible_text
from .knowledge_ranking import score_collection


def narrow(original, link):
    """Intersect the target with caller filters. Never replace a restriction."""
    fields = link.model_dump(
        include={"source_id", "document_id", "revision"}, exclude_none=True
    )
    for name, value in fields.items():
        if getattr(original, name) not in (None, value):
            return None
    return original.model_copy(update=fields)


def _identity(candidate):
    src = candidate.source
    return src.source_id, src.document_id, src.revision


def targets(primary, filters, plan):
    seeds = primary.hits[: plan.seeds]
    seen = {_identity(hit.candidate) for hit in seeds}
    for seed in seeds:
        candidate = seed.candidate
        if not candidate.source_links or not eligible_text(
            {"candidate": candidate.model_dump(exclude_none=True)}
        ):
            continue
        for link in candidate.source_links:
            scoped = narrow(filters, link)
            if scoped is None:
                continue
            # An omitted document is a wildcard within the source revision.
            # Do not let a less specific link revisit a seed or consume two
            # slots for the same target. Distinct named documents remain valid.
            key = (scoped.source_id, scoped.document_id, scoped.revision)
            if any(
                source == key[0]
                and revision == key[2]
                and (doc is None or key[1] in (None, doc))
                for source, doc, revision in seen
            ):
                continue
            seen.add(key)
            yield candidate, link, scoped


def expand(request, registry, *, deadline, cancelled):
    plan = request.follow_references
    search = request.search
    started = time.monotonic()
    if search is not None:
        deadline = min(deadline, started + search.timeout_seconds)
        filters, pool = search.filters, search.pool_size
    else:
        filters, pool = request.filters, 16

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0 or (cancelled is not None and cancelled.is_set()):
            raise PoolError(
                "deadline_or_cancelled",
                "Reference search deadline expired or cancelled",
            )
        return math.ceil(seconds)

    def lookup(scope, count):
        seconds = remaining()
        if search is not None:
            bounded = search.model_copy(
                update={
                    "filters": scope,
                    "pool_size": count,
                    "timeout_seconds": seconds,
                }
            )
            # The registry rechecks route, representation, filters and count for every hop.
            (rank,) = registry.retrieve(request.provider_id, bounded)
        else:
            rank = score_collection(request.collections[0], scope)
            rank = rank.model_copy(update={"hits": rank.hits[:count]})
        remaining()
        return rank

    slots = plan.primary_slots(pool)
    primary = lookup(filters, slots)
    paths = []
    groups = []
    status = "ok"
    for origin, link, scope in targets(primary, filters, plan):
        if len(paths) == plan.targets:
            break
        path = {
            "origin_id": origin.id,
            "origin_source": origin.source.model_dump(exclude_none=True),
            "link": link.model_dump(exclude_none=True),
            "candidate_ids": [],
        }
        paths.append(path)
        try:
            secondary = lookup(scope, plan.per_target)
        except PoolError as exc:
            if exc.code not in ("provider_timeout", "provider_failure"):
                raise
            path.update(status="unavailable", code=exc.code)
            status = "unavailable"
            continue
        path["candidate_ids"] = [h.candidate.id for h in secondary.hits]
        path["status"] = "ok" if secondary.hits else "no_match"
        groups.append(secondary.hits)
    # First hit per linked source, followed by any second hits. Preserve the
    # individual source orders in the receipt. No cross-source score averaging.
    seen = set()
    hits = []
    for index in range(plan.per_target):
        for group in groups:
            if index < len(group) and group[index].candidate.id not in seen:
                hits.append(group[index])
                seen.add(group[index].candidate.id)
    rankings = [primary.model_copy(update={"id": "primary"})]
    if hits:
        rankings.append(
            Ranking(
                id="linked",
                channel="dense",
                representation=primary.representation,
                hits=hits,
            )
        )
    return (
        rankings,
        filters,
        {
            "status": status,
            "max_candidates": pool,
            "primary_slots": slots,
            "primary_count": len(primary.hits),
            "linked_count": len(hits),
            "paths": paths,
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        },
    )
