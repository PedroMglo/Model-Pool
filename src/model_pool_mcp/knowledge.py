"""Compose ranked candidates and optional specialist judgments without storage."""

import math
import time
from collections import defaultdict
from typing import Protocol

from .contracts import Inputs, Request
from .errors import PoolError
from .knowledge_contracts import (
    EncodeChunksRequest,
    KnowledgeRequest,
    ProviderDescription,
    Ranking,
    Representation,
    SearchRequest,
    check_vector,
)
from .knowledge_evidence import (
    assess_claims,
    assess_coverage,
    compare_quantities,
    eligible_text,
    extract_mentions,
    temporal_links,
)
from .knowledge_links import expand
from .knowledge_ranking import prioritize_parents, score_collection
from .policy import admitted_request, limits
from .search import fuse_rankings
from .service import execute


class RetrievalProvider(Protocol):
    def describe(self) -> ProviderDescription: ...

    def search(self, request: SearchRequest) -> list[Ranking]: ...


class ProviderRegistry:
    def __init__(self, providers=()):
        self._providers = {}
        for provider in providers:
            description = provider.describe()
            if description.id in self._providers:
                raise ValueError("Duplicate provider ID")
            self._providers[description.id] = (provider, description)

    def discover(self):
        return [
            description.model_dump(exclude_none=True)
            for _, description in self._providers.values()
        ]

    def _resolve(self, provider_id, request):
        if provider_id not in self._providers:
            raise PoolError(
                "provider_unavailable", "Unknown or disabled retrieval provider"
            )
        provider, description = self._providers[provider_id]
        if request.strategy not in description.strategies:
            raise PoolError(
                "unsupported_strategy", "Provider does not advertise this strategy"
            )
        if request.vector and (
            request.vector.representation != description.representation
            or description.vector_profile
            and not description.vector_profile.accepts_query(request.vector)
        ):
            raise PoolError(
                "representation_mismatch", "Query space differs from provider index"
            )
        return provider, description

    def retrieve(self, provider_id, request):
        provider, description = self._resolve(provider_id, request)
        rankings = provider.search(request)
        expected = (
            {"dense", "lexical"} if request.strategy == "hybrid" else {request.strategy}
        )
        if (
            len(rankings) != len(expected)
            or not all(isinstance(rank, Ranking) for rank in rankings)
            or {rank.channel for rank in rankings} != expected
            or any(len(rank.hits) > request.pool_size for rank in rankings)
            or any(
                rank.channel == "dense"
                and (
                    rank.representation != description.representation
                    or description.vector_profile
                    and any(
                        not description.vector_profile.accepts_item(hit.candidate)
                        for hit in rank.hits
                    )
                )
                for rank in rankings
            )
            or any(
                not request.filters.matches(hit.candidate)
                for rank in rankings
                for hit in rank.hits
            )
        ):
            raise PoolError(
                "invalid_output",
                "Provider returned incompatible or out-of-scope candidates",
            )
        return rankings

    def retrieve_group(self, searches, *, deadline, cancelled):
        # Validate every authorized route and vector before executing any of them.
        for item in searches:
            self._resolve(item.provider_id, item.search)

        rankings, receipts = [], {}
        for item in searches:
            started = time.monotonic()
            receipt = receipts[item.id] = {"provider_id": item.provider_id}
            remaining = deadline - started
            if remaining <= 0 or (cancelled is not None and cancelled.is_set()):
                receipt.update(status="unavailable", code="deadline_or_cancelled")
                continue
            search = item.search.model_copy(
                update={
                    "timeout_seconds": min(
                        item.search.timeout_seconds, math.ceil(remaining)
                    )
                }
            )
            try:
                results = self.retrieve(item.provider_id, search)
            except PoolError as exc:
                if exc.code not in ("provider_timeout", "provider_failure"):
                    raise
                receipt.update(status="unavailable", code=exc.code)
            else:
                if time.monotonic() > deadline or (
                    cancelled is not None and cancelled.is_set()
                ):
                    receipt.update(status="unavailable", code="deadline_or_cancelled")
                else:
                    receipt["status"] = "ok"
                    for result in results:
                        rankings.append(
                            result.model_copy(
                                update={"id": f"{item.id}:{result.channel}"}
                            )
                        )
            receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000)
        return rankings, receipts


def _errors(out):
    return out.get("errors") or ([out["error"]] if out.get("error") else [])


def encode_chunks(request: EncodeChunksRequest, *, cancelled=None):
    chunks = request.chunks
    allowed = ("e5_passage_prefix", "paraphrase_symmetric")
    if any(c.embedding_processing not in (None, *allowed) for c in chunks):
        raise PoolError(
            "representation_mismatch",
            "Input processing differs from the passage encoder",
        )
    texts = [chunk.text for chunk in chunks]
    groups = [texts[i : i + 16] for i in range(0, len(texts), 16)]
    declared = [item.representation for item in chunks if item.representation is not None]
    expected = request.expected_representation or next(iter(declared), None)
    if any(item != expected for item in declared):
        raise PoolError("representation_mismatch", "Input chunks must share the requested index space")
    out = execute(
        Request(
            capabilities=["embed"],
            inputs=Inputs(
                embedding_batches=groups,
                embedding_role="passage",
                expected_embedding_representation=expected.representation_id if expected else None,
            ),
            language=request.language,
            policy=request.policy,
        ),
        cancelled=cancelled,
    )
    if out["status"] != "ok":
        if (out.get("error") or {}).get("code") == "representation_mismatch":
            raise PoolError(
                "representation_mismatch", "Encoder output differs from requested index space"
            )
        return {"schema_version": 1, "status": "error", "errors": _errors(out)}
    operation = out["operations"][0]
    result = out["result"]
    processing = result.get("processing")
    if processing not in allowed or result.get("role") != "passage":
        raise PoolError("invalid_output", "Missing passage processing identity")
    if any(c.embedding_processing not in (None, processing) for c in chunks):
        raise PoolError("representation_mismatch", "Different passage processing")
    representation = Representation(
        representation_id=result["representation_id"],
        dimension=result["dimension"],
        revision=operation["provenance"]["revision"],
    )
    if expected is not None and expected != representation:
        raise PoolError(
            "representation_mismatch",
            "Encoder output differs from requested index space",
        )
    if len(result["vectors"]) != len(chunks):
        raise PoolError("invalid_output", "Encoder returned an incomplete batch")
    try:
        for vector in result["vectors"]:
            check_vector(vector, representation)
    except (TypeError, ValueError):
        raise PoolError("invalid_output", "Invalid encoder vector") from None
    return {
        "schema_version": 1,
        "status": "ok",
        "role": "passage",
        "representation": representation.model_dump(),
        "items": [
            {
                "candidate": chunk.model_copy(
                    update={
                        "representation": representation,
                        "embedding_processing": processing,
                    }
                ).model_dump(exclude_none=True),
                "vector": vector,
            }
            for chunk, vector in zip(chunks, result["vectors"], strict=True)
        ],
        "provenance": operation["provenance"],
        "execution": out["execution"],
    }


def _assemble(rankings, filters, limit, independent=False):
    representations = [
        rank.representation for rank in rankings if rank.channel == "dense"
    ]
    if (
        not independent
        and representations
        and any(rep != representations[0] for rep in representations)
    ):
        raise PoolError(
            "representation_mismatch", "Dense lists declare different spaces"
        )

    candidates, lists, source_ranks = {}, {}, defaultdict(list)
    spaces = defaultdict(dict)
    encoders = defaultdict(dict)
    for rank in rankings:
        if rank.id in lists:
            raise PoolError("invalid_input", "Repeated ranking identifier")
        lists[rank.id] = []
        for position, hit in enumerate(rank.hits, 1):
            item = hit.candidate
            if not filters.matches(item):
                continue
            prior = candidates.get(item.id)
            excluded = {"representation", "embedding_processing"}
            # A source frame can be independently encoded by multiple engines.
            # Keep each encoder tied to its ranked space. Text derivatives and
            # detections continue to require identical generating provenance.
            observation = (
                independent
                and item.derivation == "direct_observation"
                and item.text is None
            )
            if observation:
                excluded.update(("model", "model_revision"))
                # All paths, including supplied and lexical ranks, must retain
                # their declared encoder. An unlabelled path cannot resolve
                # competing encoder identities, regardless of insertion order.
                encoder = (item.model, item.model_revision)
                space = (
                    item.representation.representation_id
                    if item.representation
                    else None
                )
                previous = encoders[item.id]
                if previous.setdefault(space, encoder) != encoder or (
                    None in previous and len(set(previous.values())) > 1
                ):
                    raise PoolError(
                        "candidate_conflict", "Conflicting encoder provenance"
                    )
            if prior is not None and prior.model_dump(
                exclude=excluded
            ) != item.model_dump(exclude=excluded):
                raise PoolError(
                    "candidate_conflict", "A candidate ID refers to conflicting records"
                )
            if item.representation:
                declared = spaces[item.id]
                key = item.representation.representation_id
                current = (item.representation, item.embedding_processing)
                if key in declared and declared[key] != current:
                    raise PoolError(
                        "representation_mismatch",
                        "Conflicting metadata for the same representation",
                    )
                if declared and key not in declared and not independent:
                    raise PoolError(
                        "candidate_conflict",
                        "A candidate declares different representations",
                    )
                declared[key] = current
            candidates[item.id] = item
            rank_details = {
                "ranking": rank.id,
                "channel": rank.channel,
                "position": position,
                "raw_score": hit.raw_score,
            }
            if rank.representation or (independent and item.representation):
                # An indexed vector need not have participated in a lexical score.
                field = (
                    "representation"
                    if rank.representation
                    else "indexed_representation"
                )
                rank_details[field] = item.representation.model_dump()
                if item.embedding_processing:
                    rank_details["embedding_processing"] = item.embedding_processing
                if observation and item.model:
                    rank_details.update(
                        model=item.model, model_revision=item.model_revision
                    )
            source_ranks[item.id].append(rank_details)
            lists[rank.id].append(item.id)
    active = {key: ids for key, ids in lists.items() if ids}
    if len(active) > 1:
        fused = fuse_rankings(active, limit)
        order = [(row["id"], row["score"]) for row in fused]
    else:
        order = [(key, None) for key in next(iter(active.values()), [])[:limit]]
    combined = []
    for key, score in order:
        declarations = spaces[key]
        rep, processing = (
            next(iter(declarations.values()))
            if len(declarations) == 1
            else (None, None)
        )
        candidate = candidates[key].model_copy(
            update={
                "representation": rep,
                "embedding_processing": processing,
                **(
                    {"model": None, "model_revision": None}
                    if len(set(encoders[key].values())) > 1
                    else {}
                ),
            }
        )
        combined.append(
            {
                "candidate": candidate.model_dump(exclude_none=True),
                "source_ranks": source_ranks[key],
                "fusion_score": score,
            }
        )
    return combined, "rrf" if len(active) > 1 else "supplied_order"


class _Review:
    def __init__(self, request, cancelled):
        self.request = request
        self.cancelled = cancelled
        self.deadline = time.monotonic() + limits(request.policy)["budget_seconds"]
        self.steps_left = request.policy.max_steps

    def operation(self, capability, inputs, steps):
        remaining = math.ceil(self.deadline - time.monotonic())
        if remaining <= 0 or self.cancelled is not None and self.cancelled.is_set():
            return None, {"status": "unavailable", "code": "deadline_or_cancelled"}
        if steps > self.steps_left:
            return None, {"status": "unavailable", "code": "step_budget"}
        self.steps_left -= steps
        out = execute(
            Request(
                capabilities=[capability],
                inputs=inputs,
                policy=self.request.policy.model_copy(
                    update={"max_seconds": remaining, "max_steps": steps}
                ),
                language=self.request.language,
            ),
            cancelled=self.cancelled,
        )
        if time.monotonic() > self.deadline or (
            self.cancelled is not None and self.cancelled.is_set()
        ):
            return None, {"status": "unavailable", "code": "deadline_or_cancelled"}
        if out["status"] != "ok":
            errors = _errors(out)
            # The worker distinguishes a completed empty entity search from
            # a refusal. An empty result still covers every supplied excerpt.
            if (
                capability == "extract_entities"
                and out["status"] == "abstain"
                and [error.get("code") for error in errors] == ["empty_result"]
            ):
                matches = out.get("execution", {}).get("no_matches", [])
                if len(matches) == 1 and matches[0]["capability"] == capability:
                    receipt = matches[0]
                    return {"text_count": len(inputs.texts), "entities": []}, {
                        "status": "ok",
                        "provenance": {
                            "model": receipt["model"],
                            "revision": receipt["revision"],
                        },
                        "elapsed_ms": receipt["elapsed_ms"],
                        "peak_tree_rss_kib": receipt["peak_tree_rss_kib"],
                    }
            code = (
                errors[0].get("code", "inference_unavailable")
                if errors
                else "inference_unavailable"
            )
            return None, {"status": "unavailable", "code": code}
        op = out["operations"][0]
        return out["result"], {
            "status": "ok",
            "provenance": op["provenance"],
            "elapsed_ms": op["elapsed_ms"],
            "peak_tree_rss_kib": op["peak_tree_rss_kib"],
        }


def compose(request: KnowledgeRequest, registry: ProviderRegistry, *, cancelled=None):
    request = admitted_request(request)
    if request.policy.risk == "critical":
        raise PoolError(
            "independent_verification_unavailable",
            "Knowledge review does not provide an independent critical verifier",
        )
    review = _Review(request, cancelled)
    started = time.monotonic()
    if cancelled is not None and cancelled.is_set():
        raise PoolError("cancelled", "Knowledge request cancelled")
    receipts = {}
    expansion = None
    if request.follow_references:
        rankings, filters, expansion = expand(
            request, registry, deadline=review.deadline, cancelled=cancelled
        )
    elif request.searches:
        spaces = [
            item.search.vector.representation
            for item in request.searches
            if item.search.vector
        ]
        if (
            request.fusion == "same_space"
            and spaces
            and any(space != spaces[0] for space in spaces[1:])
        ):
            raise PoolError(
                "representation_mismatch", "Dense searches declare different spaces"
            )
        rankings, receipts = registry.retrieve_group(
            request.searches, deadline=review.deadline, cancelled=cancelled
        )
        filters = request.filters
    elif request.search is not None:
        search = request.search.model_copy(
            update={
                "timeout_seconds": min(
                    request.search.timeout_seconds,
                    max(1, math.ceil(review.deadline - started)),
                )
            }
        )
        rankings = registry.retrieve(request.provider_id, search)
        if time.monotonic() > review.deadline or (
            cancelled is not None and cancelled.is_set()
        ):
            raise PoolError(
                "deadline_or_cancelled", "Retrieval deadline expired or cancelled"
            )
        filters = search.filters
    else:
        filters = request.filters
        rankings = [
            *request.rankings,
            *(
                score_collection(collection, filters)
                for collection in request.collections
            ),
        ]
    # The cross-encoder can only inspect 16 passages. Preserve the retrieval stage
    # in the response so reranking gains and losses can be audited.
    ranked, method = _assemble(
        rankings,
        filters,
        16
        if request.rerank
        else 64
        if request.selection == "distinct_parents"
        else request.limit,
        independent=request.fusion == "independent_rankings",
    )
    retrieval_order = [hit["candidate"]["id"] for hit in ranked]
    stages = {
        "retrieval": {
            "status": "unavailable"
            if any(row["status"] == "unavailable" for row in receipts.values())
            else "ok",
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            "list_sizes": {rank.id: len(rank.hits) for rank in rankings},
        }
    }
    if receipts:
        stages["retrieval"]["searches"] = receipts
    if expansion:
        stages["reference_expansion"] = expansion
    if request.collections:
        stages["retrieval"]["cosine_collections"] = [
            {
                "id": c.id,
                "items": len(c.items),
                "query": c.query.model_dump(exclude={"values"}),
            }
            for c in request.collections
        ]
    if request.rerank and ranked:
        indices = [
            index
            for index, hit in enumerate(ranked)
            if eligible_text(hit, ranking=True)
        ]
        if indices:
            eligible = [ranked[index] for index in indices]
            result, stages["rerank"] = review.operation(
                "rerank",
                Inputs(
                    query=request.query,
                    passages=[hit["candidate"]["text"] for hit in eligible],
                ),
                1,
            )
            if result:
                for index, row in zip(indices, result["ranking"], strict=True):
                    ranked[index] = {
                        **eligible[row["index"]],
                        "rerank_score": row["score"],
                    }
        else:
            stages["rerank"] = {"status": "skipped", "code": "no_textual_evidence"}
    if request.selection == "distinct_parents":
        ranked, count = prioritize_parents(ranked)
        stages["selection"] = {
            "status": "ok",
            "method": request.selection,
            "parents_in_pool": count,
            "input_count": len(ranked),
        }
    ranked = ranked[: request.limit]
    exact_duplicates = {}
    first = {}
    for hit in ranked:
        item = hit["candidate"]
        key = item.get("text")
        if key is None:
            continue
        if key in first:
            exact_duplicates[item["id"]] = first[key]
        else:
            first[key] = item["id"]

    requirements = assess_coverage(request.requirements, ranked)
    differences = False
    if request.quantities:
        stage = compare_quantities(request.quantities, ranked)
        stages["quantities"] = stage
        differences = any(r["status"] != "equal" for r in stage["comparisons"])
    if request.temporal_alignment:
        stages["temporal_alignment"] = temporal_links(ranked)
    if request.entity_labels:
        stages["entities"] = extract_mentions(request.entity_labels, ranked, review)
    judgments = []
    if request.claims:
        judgments, stages["nli"] = assess_claims(request.claims, ranked, review)
    if any(stage["status"] == "unavailable" for stage in stages.values()):
        status = "partial"
    elif not ranked:
        status = "insufficient_evidence"
    else:
        status = "ok"
    coverage = {
        "supported_claims": sum(
            item["status"] == "documentary_support" for item in judgments
        ),
        "requested_claims": len(judgments),
    }
    if requirements:
        coverage["requirements"] = requirements
    return {
        "schema_version": 1,
        "status": status,
        "mode": "provider" if request.search or request.searches else "consumer",
        "provider_id": request.provider_id,
        "method": method,
        "retrieval_order": retrieval_order,
        "hits": ranked,
        "exact_duplicates": exact_duplicates,
        "claims": judgments,
        "coverage": coverage,
        "abstained": status != "ok"
        or differences
        or (request.temporal_alignment and not stages["temporal_alignment"]["links"])
        or any(not item["met"] for item in requirements)
        or any(item["status"] != "documentary_support" for item in judgments),
        "stages": stages,
        "limitations": [
            "Source references identify supplied excerpts. Source authentication belongs to the consumer.",
            "Ranking and NLI scores are uncalibrated. Documentary support is scoped to the reviewed excerpt.",
            "Contradiction means competing judgments about the same supplied claim within the reviewed shortlist.",
        ],
    }
