"""Flag possible contradictions for review, using the same model in both directions."""

from examples.paired_claims import candidate


async def review_contradictions(analyze, pairs, language="en"):
    """Return one review flag per input. False means no flag, never proof of agreement.

    Pass an async function accepting one structured request. Supply one batch of
    1–64 pairs. No evidence is added. Only strong contradictory predictions
    trigger a second evaluation with premise and hypothesis exchanged.
    """
    if not 1 <= len(pairs) <= 64:
        raise ValueError("Expected one batch of 1–64 pairs")

    async def evaluate(batch):
        response = await analyze(
            {
                "language": language,
                "capabilities": ["verify_claim"],
                "inputs": {"claim_pairs": batch},
                "policy": {
                    "max_steps": len(batch),
                    "max_threads": 1,
                    "max_seconds": 90,
                    "max_mib": 3072,
                    "include_intermediate": True,
                },
            }
        )
        if (
            response["status"] != "ok"
            or response.get("errors")
            or response.get("error")
        ):
            raise ValueError("Incomplete review")
        result = response["result"]
        (proof,) = response["evidence"]
        relations = result["relations"]
        if (
            len(relations) != len(batch)
            or proof["capability"] != "verify_claim"
            or proof["value"] != result
            or proof["location"]["pair_indices"] != list(range(len(batch)))
            or response["result_evidence"] != {"verify": [proof["id"]]}
        ):
            raise ValueError("Unbound results")
        return [
            i for i, row in enumerate(relations) if candidate(row, i) == "contradiction"
        ], proof["provenance"]

    first, source = await evaluate(pairs)
    flags = [False] * len(pairs)
    if first:
        backwards = [
            {"claim": pairs[i]["evidence"], "evidence": pairs[i]["claim"]}
            for i in first
        ]
        confirmed, second = await evaluate(backwards)
        if any(source[k] != second[k] for k in ("model", "revision")):
            raise ValueError("Provider changed")
        for position in confirmed:
            flags[first[position]] = True
    return flags
