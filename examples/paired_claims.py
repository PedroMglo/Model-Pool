"""Triage pre-aligned translations. This is a review aid, never an independent check."""

import math

LABELS = {"contradiction", "entailment", "neutral"}


def candidate(row, index):
    if type(row.get("index")) is not int or row["index"] != index:
        raise ValueError("Prediction order changed")
    scores = row["scores"]
    label = row["relation"]
    if (
        set(scores) != LABELS
        or label not in LABELS
        or not all(
            type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 1
            for v in scores.values()
        )
        or abs(sum(scores.values()) - 1) > 1e-5
        or scores[label] != max(scores.values())
    ):
        raise ValueError("Invalid relation scores")
    return label if scores[label] >= 0.98 else None


async def triage(analyze, pairs, first="en", second="pt"):
    """Pass an async analyze(request) and {id: {language: {claim, evidence}}}.

    Identities and translation equivalence are the caller's responsibility.
    Limit each request to the server's pair and text budgets. If any call fails,
    no partial suggestions are returned. Both reviews can make the same error.
    """
    if not pairs or first == second:
        raise ValueError("Supply paired variants in two languages")

    async def evaluate(lang, ids):
        answers = {}
        batch = []
        size = 0

        async def submit():
            response = await analyze(
                {
                    "language": lang,
                    "capabilities": ["verify_claim"],
                    "inputs": {"claim_pairs": [pairs[key][lang] for key in batch]},
                    "policy": {
                        "max_steps": len(batch),
                        "max_threads": 1,
                        "max_mib": 3072,
                        "max_seconds": 90,
                        "include_intermediate": True,
                    },
                }
            )
            if response["status"] != "ok" or response.get("errors"):
                raise ValueError("Incomplete review")
            result = response["result"]
            predictions = result["relations"]
            (proof,) = response["evidence"]
            if (
                len(predictions) != len(batch)
                or proof["capability"] != "verify_claim"
                or response["result_evidence"] != {"verify": [proof["id"]]}
                or proof["location"]["pair_indices"] != list(range(len(batch)))
                or proof["value"] != result
            ):
                raise ValueError("Unbound predictions")
            for j, (key, row) in enumerate(zip(batch, predictions, strict=True)):
                answers[key] = candidate(row, j)

        for key in ids:
            item = pairs[key][lang]
            length = len(item["claim"]) + len(item["evidence"])
            if batch and (len(batch) == 64 or size + length > 120000):
                await submit()
                batch = []
                size = 0
            batch.append(key)
            size += length
        if batch:
            await submit()
        return answers

    primary = await evaluate(first, pairs)
    secondary = await evaluate(
        second, [key for key, answer in primary.items() if answer]
    )
    return {
        key: answer if answer == secondary.get(key) else None
        for key, answer in primary.items()
    }
