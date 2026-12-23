"""Source-scoped reviews of the final shortlist. No storage or generation."""

import math
import re
from decimal import Decimal
from itertools import combinations

from .contracts import Inputs
from .knowledge_contracts import TEXT_DERIVATIONS, Candidate


def temporal_links(ranked):
    """Relate exact source times on the final shortlist, independent of scores."""
    groups = {}
    excluded = []
    for hit in ranked:
        item = hit["candidate"]
        src = item["source"]
        cause = None
        if "timestamp_start" not in src:
            cause = "missing_time"
        elif not src.get("source_id") or not src.get("revision", "").strip():
            cause = "unversioned_source"
        if cause:
            excluded.append({"candidate_id": item["id"], "reason": cause})
            continue
        origin = src["source_id"], src.get("document_id"), src["revision"]
        groups.setdefault(origin, []).append(item)

    links = []
    for candidates in groups.values():
        for a, b in combinations(candidates, 2):
            left, right = a["source"], b["source"]
            x, y = left["timestamp_start"], right["timestamp_start"]
            u, v = left.get("timestamp_end"), right.get("timestamp_end")
            start = max(x, y)
            if u is not None and v is not None:
                end = min(u, v)
                if end <= start:
                    continue
                relation = "overlap"
            else:
                # A point at the exclusive end belongs to the next interval.
                if not (x == start if u is None else start < u):
                    continue
                if not (y == start if v is None else start < v):
                    continue
                relation = "coincident" if u is v is None else "point_in_interval"
                end = None
            links.append(
                {
                    "candidate_ids": [a["id"], b["id"]],
                    "relation": relation,
                    "timestamp_start": start,
                    "timestamp_end": end,
                }
            )
    return {
        "status": "ok" if links else "insufficient_evidence",
        "basis": "source_timestamps",
        "links": links,
        "excluded": excluded,
        "limitations": [
            "Coincidence uses the supplied source clock and revision. It does not establish semantic agreement or causality."
        ],
    }


def eligible_text(hit, *, ranking=False):
    candidate = hit["candidate"]
    source = candidate["source"]
    derivation = candidate.get("derivation")
    modality = source.get("modality")
    if modality in ("image", "audio", "video"):
        # A caller cannot turn a visual observation into a text premise by
        # declaring it native or attaching a caption as a structured record.
        if derivation == "ocr":
            if modality == "audio":
                return False
        elif derivation != "transcript" or modality == "image":
            return False
    return (
        bool(candidate.get("text"))
        and candidate.get("quality", {}).get("truncated", "false").strip().casefold()
        == "false"
        and (
            derivation is None
            or derivation in TEXT_DERIVATIONS
            or ranking
            and derivation == "translated_text"
        )
    )


def assess_coverage(requirements, ranked):
    if not requirements:
        return []
    items = [Candidate.model_validate(hit["candidate"]) for hit in ranked]
    rows = []
    for requirement in requirements:
        matching = [item for item in items if requirement.filters.matches(item)]
        sources = {
            i.source.source_id for i in matching if i.source.source_id is not None
        }
        rows.append(
            {
                "id": requirement.id,
                "met": len(sources) >= requirement.minimum_sources,
                "minimum_sources": requirement.minimum_sources,
                "distinct_sources": len(sources),
                "candidate_ids": [item.id for item in matching],
            }
        )
    return rows


def check_citation(citation, by_id):
    """The quote must match the nominated location, even when it occurs elsewhere."""
    hit = by_id.get(citation.candidate_id)
    start, end = citation.start, citation.start + len(citation.quote)
    receipt = {"candidate_id": citation.candidate_id, "start": start, "end": end}
    if hit is None:
        return {**receipt, "status": "outside_shortlist"}
    candidate = hit["candidate"]
    if (
        citation.revision is not None
        and candidate["source"].get("revision") != citation.revision
    ):
        return {**receipt, "status": "revision_mismatch"}
    if not eligible_text(hit):
        return {**receipt, "status": "ineligible_derivation"}
    if candidate["text"][start:end] != citation.quote:
        return {**receipt, "status": "quote_mismatch"}
    if "start" in candidate:
        receipt.update(
            source_start=candidate["start"] + start, source_end=candidate["start"] + end
        )
    return {**receipt, "status": "matched"}


def _quantity(text, citation, spec):
    # Only complete, explicitly delimited scalar fields. Never interpret a
    # suffix of a signed or grouped number, unit prefix or prose fragment.
    before = text[: citation.start].rstrip(" \t")
    after = text[citation.start + len(citation.quote) :].lstrip(" \t")
    if (before and before[-1] not in ":=|;\n") or (after and after[0] not in "|;\r\n"):
        return None
    match = re.fullmatch(
        r"([+-]?[0-9]{1,32}(?:"
        + re.escape(spec.decimal_separator)
        + r"[0-9]{1,12})?)[ \t]+"
        + re.escape(spec.unit),
        citation.quote,
    )
    return Decimal(match[1].replace(",", ".")) if match else None


def compare_quantities(requests, ranked):
    """Report only the relation between explicitly cited scalar observations."""
    by_id = {hit["candidate"]["id"]: hit for hit in ranked}
    results = []
    for spec in requests:
        checks = []
        readings = set()
        sources = set()
        for citation in spec.citations:
            receipt = check_citation(citation, by_id)
            checks.append(receipt)
            if receipt["status"] != "matched":
                continue
            item = by_id[citation.candidate_id]["candidate"]
            origin = item["source"].get("source_id")
            value = _quantity(item["text"], citation, spec)
            if not origin:
                receipt["status"] = "missing_source"
            elif value is None:
                receipt["status"] = "unsupported_field"
            else:
                readings.add(value)
                sources.add(origin)
        complete = len(sources) >= 2 and all(r["status"] == "matched" for r in checks)
        results.append(
            {
                "id": spec.id,
                "unit": spec.unit,
                "decimal_separator": spec.decimal_separator,
                "citations": checks,
                "distinct_sources": len(sources),
                "status": ("equal" if len(readings) == 1 else "different")
                if complete
                else "unresolved",
            }
        )
    return {
        "status": "ok",
        "comparisons": results,
        "scope": "Only the cited fields in the declared format. The caller establishes subject and period. No unit conversion or independent fact verification.",
    }


def _scope(claim, by_id, selected):
    if not claim.citations:
        return selected, []
    checks = [check_citation(cite, by_id) for cite in claim.citations]
    if any(check["status"] != "matched" for check in checks):
        return [], checks
    # Keep surrounding context, including negations outside the supplied quote.
    return [by_id[cite.candidate_id] for cite in claim.citations], checks


def _claim_checks(claims, scopes, review):
    pairs = [
        {"claim": claim.text, "evidence": hit["candidate"]["text"]}
        for claim, (hits, _) in zip(claims, scopes, strict=True)
        for hit in hits
    ]
    if not pairs:
        return [], {"status": "skipped", "code": "no_candidates"}
    if sum(len(pair["claim"]) + len(pair["evidence"]) for pair in pairs) > 120000:
        return [], {"status": "unavailable", "code": "input_limit"}
    result, info = review.operation(
        "verify_claim", Inputs(claim_pairs=pairs), len(pairs)
    )
    if result is None:
        return [], info
    relations = result.get("relations")
    if (
        not isinstance(relations, list)
        or len(relations) != len(pairs)
        or not all(_valid_nli(row) for row in relations)
    ):
        return [], {**info, "status": "unavailable", "code": "invalid_output"}
    return relations, info


def _valid_nli(row):
    scores = row.get("scores") if isinstance(row, dict) else None
    return (
        isinstance(scores, dict)
        and set(scores) == {"entailment", "neutral", "contradiction"}
        and row.get("relation") in scores
        and all(
            type(value) in (float, int) and math.isfinite(value) and 0 <= value <= 1
            for value in scores.values()
        )
        and abs(sum(scores.values()) - 1) <= 1e-5
        and scores[row["relation"]] == max(scores.values())
    )


def decisive_relation(row):
    """Apply the existing v1 abstention rule to one validated NLI result."""
    first, second, _ = sorted(row["scores"].values(), reverse=True)
    if first >= 0.8 and first - second >= 0.2 and row["relation"] != "neutral":
        return row["relation"]
    return None


def assess_claims(claims, ranked, review):
    by_id = {hit["candidate"]["id"]: hit for hit in ranked}
    selected = [hit for hit in ranked if eligible_text(hit)]
    scopes = [_scope(claim, by_id, selected) for claim in claims]
    relations, info = _claim_checks(claims, scopes, review)
    if len(selected) != len(ranked):
        info["excluded_candidates"] = [
            key for key, hit in by_id.items() if not eligible_text(hit)
        ]
        if not selected:
            info["code"] = "no_textual_evidence"
    if not any(scope for scope, _ in scopes) and any(checks for _, checks in scopes):
        info["code"] = "unverified_citations"
    judgments = []
    offset = 0
    for claim, (scope, citations) in zip(claims, scopes, strict=True):
        support, contradiction, checks = [], [], []
        for row, hit in zip(relations[offset : offset + len(scope)], scope):
            key = hit["candidate"]["id"]
            scores = row["scores"]
            relation = row["relation"]
            accepted = decisive_relation(row) is not None
            checks.append(
                {
                    "candidate_id": key,
                    "relation": relation,
                    "basis": hit["candidate"].get("derivation", "supplied_text"),
                    "scores": scores,
                    "decisive": accepted,
                }
            )
            if accepted and relation == "entailment":
                support.append(key)
            if accepted and relation == "contradiction":
                contradiction.append(key)
        offset += len(scope)
        status = (
            "conflicting_evidence"
            if support and contradiction
            else "documentary_support"
            if support
            else "contradictory_evidence"
            if contradiction
            else "insufficient_evidence"
        )
        result = {
            "claim": claim.model_dump(exclude_defaults=True),
            "status": status,
            "support": support,
            "contradiction": contradiction,
            "checks": checks,
        }
        if citations:
            result["citations"] = citations
        judgments.append(result)
    return judgments, info


def extract_mentions(labels, ranked, review):
    """Attach GLiNER results without changing the observation or its derivation."""
    selected = [hit for hit in ranked if eligible_text(hit)]
    if not selected:
        return {"status": "skipped", "code": "no_textual_evidence"}
    texts = [hit["candidate"]["text"] for hit in selected]
    result, info = review.operation(
        "extract_entities", Inputs(texts=texts, labels=labels), 1
    )
    if result is None:
        return info
    projected = [[] for _ in texts]
    invalid = {**info, "status": "unavailable", "code": "invalid_output"}
    if result.get("text_count") != len(texts) or not isinstance(
        result.get("entities"), list
    ):
        return invalid
    if len(result["entities"]) > 1024:
        return {**info, "status": "unavailable", "code": "output_limit"}
    for row in result["entities"]:
        if not isinstance(row, dict):
            return invalid
        index, start, end, score = (
            row.get(k) for k in ("text_index", "start", "end", "score")
        )
        if not (
            all(type(v) is int for v in (index, start, end))
            and 0 <= index < len(texts)
            and 0 <= start < end <= len(texts[index])
            and texts[index][start:end] == row.get("text")
            and row.get("label") in labels
            and type(score) in (float, int)
            and math.isfinite(score)
            and 0 <= score <= 1
        ):
            return invalid
        mention = {
            "text": row["text"],
            "label": row["label"],
            "start": start,
            "end": end,
            "score": score,
        }
        base = selected[index]["candidate"].get("start")
        if base is not None:
            mention.update(source_start=base + start, source_end=base + end)
        projected[index].append(mention)
    for hit, spans in zip(selected, projected, strict=True):
        hit["entities"] = spans
    return {**info, "reviewed": len(texts), "mentions": len(result["entities"])}
