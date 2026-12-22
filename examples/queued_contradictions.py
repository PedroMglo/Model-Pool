"""Collect second readings across a single caller's list. Never mix jobs or consumers."""

from examples.claim_intake import prepare_claim_batches
from examples.paired_claims import candidate


async def queued_review(analyze, records, language="en"):
    """Review a finite collection and return flags in original order.

    All batches must succeed with the same provider revision. A positive flag
    requests human review. A negative flag does not establish agreement.
    """
    if not isinstance(records, (list, tuple)) or not records:
        raise ValueError("An empty list cannot yield a review")
    source = None

    async def evaluate(items):
        nonlocal source
        batches, invalid = prepare_claim_batches(items, language)
        if invalid:
            raise ValueError("Invalid pair in review")
        hits = []
        for ids, request in batches:
            request["policy"].update(max_threads=1, max_seconds=90, max_mib=3072)
            result = await analyze(request)
            if result["status"] != "ok" or result.get("error") or result.get("errors"):
                raise ValueError("Incomplete review")
            (proof,) = result["evidence"]
            identity = (proof["provenance"]["model"], proof["provenance"]["revision"])
            if source is None:
                source = identity
            relations = result["result"]["relations"]
            if (
                not all(isinstance(s, str) and s for s in identity)
                or identity != source
                or len(relations) != len(ids)
                or proof["capability"] != "verify_claim"
                or proof["location"]["pair_indices"] != list(range(len(ids)))
                or proof["value"] != result["result"]
                or result["result_evidence"] != {"verify": [proof["id"]]}
            ):
                raise ValueError("Unbound results or provider change")
            for j, row in enumerate(relations):
                if candidate(row, j) == "contradiction":
                    hits.append(ids[j])
        return hits

    # Take a snapshot before awaiting the client so an input edit cannot
    # redirect a queued confirmation to another row.
    original = [dict(row) for row in records]
    first = await evaluate(original)
    pending = [
        {"claim": original[i]["evidence"], "evidence": original[i]["claim"]}
        for i in first
    ]
    accepted = await evaluate(pending) if pending else []
    flags = [False] * len(original)
    for position in accepted:
        flags[first[position]] = True
    return flags
