"""Stateless selection and scoring of caller-supplied representations."""

import math

from .knowledge_contracts import Hit, Ranking, VectorCollection


def score_collection(collection: VectorCollection, filters):
    """Rank filtered items in their declared space. Never return the vectors."""
    query = collection.query.values
    norm = math.hypot(*query)
    hits = []
    for item in collection.items:
        if not filters.matches(item.candidate):
            continue
        product = math.fsum(a * b for a, b in zip(query, item.vector, strict=True))
        similarity = product / (norm * math.hypot(*item.vector))
        hits.append(
            Hit(candidate=item.candidate, raw_score=max(-1.0, min(1.0, similarity)))
        )
    hits.sort(key=lambda hit: (-hit.raw_score, hit.candidate.id))
    return Ranking(
        id=collection.id,
        channel="dense",
        representation=collection.query.representation,
        hits=hits,
    )


def prioritize_parents(hits):
    """Reserve a first pass for one result per explicitly scoped parent."""
    first, repeated, seen = [], [], set()
    for hit in hits:
        source = hit["candidate"]["source"]
        if "parent_id" not in source:
            first.append(hit)
            continue
        parent = tuple(
            source.get(key)
            for key in ("source_id", "document_id", "revision", "parent_id")
        )
        if parent in seen:
            repeated.append(hit)
        else:
            first.append(hit)
            seen.add(parent)
    return first + repeated, len(seen)
