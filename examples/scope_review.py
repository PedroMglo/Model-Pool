"""Review a caller-defined catalogue with topics that can only veto a suggestion."""

import asyncio
import math

from examples.paired_claims import candidate
from examples.topic_review import TEMPLATES, proof, unit


def catalogue(allowed, excluded):
    """The same topic or description must not belong to two classes."""
    entries = [*allowed.items(), *excluded.items()]
    if not 2 <= len(allowed) <= len(entries) <= 8:
        raise ValueError("Supply at least two allowed topics and up to eight in total")
    labels, descriptions = zip(*entries, strict=True)
    owners = {}
    for i, pair in enumerate(entries):
        for phrase in pair:
            if not isinstance(phrase, str) or not phrase.strip():
                raise ValueError("Empty catalogue entry")
            key = " ".join(phrase.split()).casefold()
            if owners.setdefault(key, i) != i:
                raise ValueError("Conflicting catalogue entries")
    return labels, descriptions


def proposal(signal, count):
    """Unknown topics compete with candidates but cannot become suggestions."""
    order = sorted(range(count), key=lambda i: -signal["descriptions"][i])
    first, second = order[:2]
    best = signal["descriptions"][first]
    gap = best - signal["descriptions"][second]
    if best <= max(signal["descriptions"][count:], default=-math.inf):
        reason = "outside_catalogue"
    elif gap < 0.01:
        reason = "ambiguous"
    else:
        return first, None
    return None, reason


def decide(signal, names, count):
    first, reason = proposal(signal, count)
    if first is not None:
        if signal["support"][1] >= 0.8:
            return {"status": "review", "suggestion": names[first]}
        reason = "weak_support"
    return {"status": "abstain", "suggestion": None, "reason": reason}


async def measure(analyze, texts, allowed, excluded, language, policy, *, paired=True):
    """Diagnostic paired comparison. Retain scores privately for replay."""
    names, descriptions = catalogue(allowed, excluded)
    count = len(allowed)
    texts = tuple(texts)
    if (
        language not in TEMPLATES
        or not 1 <= len(texts) <= 16
        or any(not isinstance(t, str) or not t.strip() for t in texts)
    ):
        raise ValueError("Expected 1 to 16 texts and pt or en")
    if policy.get("max_steps", 64) < (2 if paired else 1) * len(texts):
        raise ValueError("Not enough steps for the paired check")

    async def request(cap, inputs):
        response = await analyze(
            {
                "language": language,
                "capabilities": [cap],
                "inputs": inputs,
                "policy": policy | {"include_intermediate": True},
            }
        )
        return proof(response, cap, "verify" if cap == "verify_claim" else cap)

    async def encode(items, role):
        entry = await request("embed", {"texts": list(items), "embedding_role": role})
        data = entry["value"]
        if (
            data["role"] != role
            or not data["representation_id"]
            or len(data["vectors"]) != len(items)
            or any(len(v) != data["dimension"] for v in data["vectors"])
        ):
            raise ValueError("Incomplete embedding batch")
        return data["representation_id"], [unit(v) for v in data["vectors"]]

    space, topics = await encode(names + descriptions, "passage")
    other, queries = await encode(texts, "query")
    if space != other:
        raise ValueError("Embedding space changed")
    signals = []
    pairs = []
    positions = []
    for text, query in zip(texts, queries, strict=True):
        scores = [
            math.fsum(a * b for a, b in zip(query, v, strict=True)) for v in topics
        ]
        row = {
            "names": scores[: len(names)],
            "descriptions": scores[len(names) :],
            "support": [None, None],
        }
        for variant, (key, phrases) in enumerate(
            (("names", names), ("descriptions", descriptions))
        ):
            if paired:
                selected = max(range(count), key=lambda j, r=row[key]: r[j])
            elif key == "names":
                continue
            else:
                selected, _ = proposal(row, count)
                if selected is None:
                    continue
            positions.append((len(signals), variant))
            pairs.append(
                {
                    "evidence": text,
                    "claim": TEMPLATES[language].format(phrases[selected]),
                }
            )
        signals.append(row)
    if not pairs:
        return signals
    checked = await request("verify_claim", {"claim_pairs": pairs})
    predictions = checked["value"]["relations"]
    if len(predictions) != len(pairs) or checked["location"]["pair_indices"] != list(
        range(len(pairs))
    ):
        raise ValueError("Incomplete topic checks")
    for j, item in enumerate(predictions):
        candidate(item, j)
        source, variant = positions[j]
        signals[source]["support"][variant] = item["scores"]["entailment"]
    return signals


async def review(analyze, texts, allowed, excluded, language, policy, *, seconds=120):
    """Verify only proposals that survive the scope and ambiguity checks.

    allowed and excluded map short topic names to descriptions. Exclusions
    are semantic hints. The caller must enforce its own access policy.
    """
    allowed, excluded = dict(allowed), dict(excluded)
    signals = await asyncio.wait_for(
        measure(analyze, texts, allowed, excluded, language, policy, paired=False),
        timeout=seconds,
    )
    return [decide(row, tuple(allowed), len(allowed)) for row in signals]
