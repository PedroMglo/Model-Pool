"""Queue existing translation proposals for human review via local MCP.

Cross-language entailment scores are uncalibrated. A high score is not
evidence of translation equivalence. The caller retains every decision.
"""

from examples.paired_claims import candidate


async def assess(analyze, pairs):
    """Return directional entailment scores in the original proposal order."""
    if not isinstance(pairs, list) or len(pairs) > 4096:
        raise ValueError("Supply at most 4096 proposals")
    for pair in pairs:
        if (
            not isinstance(pair, (tuple, list))
            or len(pair) != 2
            or not all(isinstance(s, str) and s.strip() and len(s) <= 900 for s in pair)
        ):
            raise ValueError("Expected two nonempty passages up to 900 characters")
    scores = []
    for offset in range(0, len(pairs), 32):
        chunk = pairs[offset : offset + 32]
        payload = [
            {"evidence": a, "claim": b}
            for left, right in chunk
            for a, b in ((left, right), (right, left))
        ]
        response = await analyze(
            {
                "language": "multilingual",
                "capabilities": ["verify_claim"],
                "inputs": {"claim_pairs": payload},
                "policy": {
                    "max_steps": len(payload),
                    "max_threads": 1,
                    "max_mib": 3072,
                    "max_seconds": 90,
                    "include_intermediate": True,
                },
            }
        )
        if (
            response.get("status") != "ok"
            or response.get("error")
            or response.get("errors")
        ):
            raise ValueError("Incomplete review")
        result = response["result"]
        rows = result["relations"]
        (proof,) = response["evidence"]
        if (
            len(rows) != len(payload)
            or proof["capability"] != "verify_claim"
            or proof["location"]["pair_indices"] != list(range(len(payload)))
            or response["result_evidence"] != {"verify": [proof["id"]]}
            or proof["value"] != result
        ):
            raise ValueError("Unbound review scores")
        for i, row in enumerate(rows):
            candidate(row, i)
            scores.append(row["scores"]["entailment"])
    return list(zip(scores[::2], scores[1::2], strict=True))


def order(queues, scores):
    """Compare two directions and equal-rank fusion at the same inspection volume."""
    links = queues["proposal"]
    edges = set(links)
    if (
        len(edges) != len(links)
        or set(scores) != edges
        or any(len(q) != len(links) or set(q) != edges for q in queues.values())
    ):
        raise ValueError("Mismatched assignments")
    for values in scores.values():
        if len(values) != 2 or any(
            type(x) not in (int, float) or not 0 <= x <= 1 for x in values
        ):
            raise ValueError("Invalid entailment scores")
    directed = {
        name: sorted(links, key=lambda k: (fn(scores[k]), k))
        for name, fn in (
            ("forward", lambda p: p[0]),
            ("reverse", lambda p: p[1]),
            ("minimum", min),
        )
    }
    base = {k: i for i, k in enumerate(links)}
    weak = {k: i for i, k in enumerate(directed["minimum"])}
    fused = sorted(links, key=lambda k: (base[k] + weak[k], base[k], k))
    return {**queues, **directed, "fused": fused}
