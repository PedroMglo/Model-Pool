"""Experimental topic triage via MCP. Suggestions require human review."""

import math

from examples.paired_claims import candidate

TEMPLATES = {"pt": "Este texto é sobre {}.", "en": "This text is about {}."}


def proof(response, cap, goal):
    if response["status"] != "ok" or response.get("errors"):
        raise ValueError("Incomplete response")
    (entry,) = response["evidence"]
    if (
        entry["capability"] != cap
        or entry["value"] != response["result"]
        or response["result_evidence"] != {goal: [entry["id"]]}
        or entry["depends_on"]
    ):
        raise ValueError("Unbound evidence")
    return entry


def unit(vector):
    if (
        not vector
        or any(type(x) not in (int, float) or not math.isfinite(x) for x in vector)
        or abs(math.hypot(*vector) - 1) > 1e-4
    ):
        raise ValueError("Expected finite normalized embedding")
    return vector


async def review(analyze, texts, labels, language, policy):
    """Call analyze three times per block. Return only after validating the entire block.

    The caller must enforce a total deadline across requests. Treat scores as
    ranking signals. The second model checks only the first model's favourite.
    """
    template = TEMPLATES[language]
    if (
        not (1 <= len(texts) <= 16 and 2 <= len(labels) <= 16)
        or any(not isinstance(t, str) or not t.strip() for t in [*texts, *labels])
        or len({t.strip().casefold() for t in labels}) != len(labels)
    ):
        raise ValueError("Expected texts and distinct topics")

    async def request(cap, inputs):
        return await analyze(
            {
                "capabilities": [cap],
                "inputs": inputs,
                "language": language,
                "policy": policy | {"include_intermediate": True},
            }
        )

    async def encode(items, role):
        response = await request(
            "embed", {"texts": list(items), "embedding_role": role}
        )
        entry = proof(response, "embed", "embed")
        data = entry["value"]
        if (
            data["role"] != role
            or len(data["vectors"]) != len(items)
            or not data["representation_id"]
            or any(len(v) != data["dimension"] for v in data["vectors"])
        ):
            raise ValueError("Incomplete embeddings")
        return data["representation_id"], list(map(unit, data["vectors"]))

    space, topics = await encode(labels, "passage")
    other, queries = await encode(texts, "query")
    if space != other:
        raise ValueError("Embedding space changed")
    scores = [
        [math.fsum(a * b for a, b in zip(v, w, strict=True)) for w in topics]
        for v in queries
    ]
    choices = [
        sorted(range(len(labels)), key=lambda j, row=row: -row[j]) for row in scores
    ]
    pairs = [
        {"evidence": text, "claim": template.format(labels[order[0]])}
        for text, order in zip(texts, choices, strict=True)
    ]
    checked = proof(
        await request("verify_claim", {"claim_pairs": pairs}), "verify_claim", "verify"
    )
    if checked["location"]["pair_indices"] != list(range(len(texts))):
        raise ValueError("Incomplete pair coverage")
    result = []
    for i, (row, order, pred) in enumerate(
        zip(scores, choices, checked["value"]["relations"], strict=True)
    ):
        candidate(pred, i)
        top, second = order[:2]
        gap = row[top] - row[second]
        support = pred["scores"]["entailment"]
        suggest = gap >= 0.01 and support >= 0.8
        result.append(
            {
                "index": i,
                "scores": row,
                "proposed": labels[top],
                "support": support,
                "suggestion": labels[top] if suggest else None,
                "status": "review" if suggest else "abstain",
            }
        )
    return result
