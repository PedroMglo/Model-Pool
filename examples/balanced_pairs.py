"""Experimental one-to-one suggestions from independent MCP passage batches.

Supply normalized vectors for two unordered lists. Every encoder must see the
same items in the same order. Scores are allocation weights, not probabilities.
The caller reviews suggestions and decides whether to act on them.
"""

import math

import numpy as np

from examples.centered_pairs import cosine


def similarity(spaces, *, first_weight):
    """Combine scores only after each encoder compares the two lists."""
    if len(spaces) not in (1, 2) or type(first_weight) not in (float, int):
        raise ValueError("Expected one or two spaces and a numeric weight")
    if len(spaces) == 1 and first_weight == 1:
        return cosine(*spaces[0], centered=True)
    if len(spaces) != 2 or not 0 < first_weight < 1:
        raise ValueError(
            "Use weight 1 for a single encoder or a positive share for each"
        )
    a, b = (cosine(*space, centered=True) for space in spaces)
    if a.shape != b.shape:
        raise ValueError("Mismatched lists")
    return first_weight * a + (1 - first_weight) * b


def allocate(scores, *, null, temperature, balanced):
    """Allocate at most one unit per endpoint, leaving spare capacity for gaps.

    Each endpoint has a unit-weight outside option. Geometric damping updates
    the two sides simultaneously. After 32 fixed rounds remove any excess mass
    at either endpoint. The local control uses only the first row and column
    totals, without any exchange of information between competing endpoints.
    """
    s = np.asarray(scores, dtype=np.float64)
    if (
        s.ndim != 2
        or min(s.shape) < 2
        or max(s.shape) > 128
        or not np.isfinite(s).all()
        or np.any(np.abs(s) > 1 + 1e-12)
        or type(balanced) is not bool
        or type(null) not in (int, float)
        or not -1 <= null <= 1
        or type(temperature) not in (int, float)
        or not 0.02 <= temperature <= 1
    ):
        raise ValueError("Expected bounded similarities and allocation parameters")
    affinity = np.exp((s - null) / temperature)
    if not balanced:
        return affinity / np.maximum(
            1 + affinity.sum(axis=1, keepdims=True), 1 + affinity.sum(axis=0)
        )
    u, v = np.ones(len(s)), np.ones(s.shape[1])
    for _ in range(32):
        u, v = np.sqrt(u / (1 + affinity @ v)), np.sqrt(v / (1 + affinity.T @ u))
    weights = (u[:, None] * affinity) * v
    return weights / np.maximum(
        1, np.maximum(weights.sum(axis=1, keepdims=True), weights.sum(axis=0))
    )


def decide(weights, *, threshold, support):
    """A strict majority gives at most one proposal for any source or target."""
    w = np.asarray(weights, dtype=np.float64)
    if (
        w.ndim != 2
        or min(w.shape) < 2
        or max(w.shape) > 128
        or not np.isfinite(w).all()
        or np.any(w < 0)
        or any(np.any(w.sum(axis=axis) > 1 + 1e-10) for axis in (0, 1))
        or type(threshold) not in (int, float)
        or not 0.500001 <= threshold <= 1
        or type(support) not in (int, float)
        or not 0 <= support <= 1
    ):
        raise ValueError("Invalid allocation or gate")
    rows, cols = np.nonzero(w >= threshold)
    if len(rows) < math.ceil(support * len(w)):
        return []
    return [(int(i), int(j)) for i, j in zip(rows, cols, strict=True)]


def propose(spaces, *, first_weight, null, temperature, balanced, threshold, support):
    scores = similarity(spaces, first_weight=first_weight)
    weights = allocate(scores, null=null, temperature=temperature, balanced=balanced)
    links = decide(weights, threshold=threshold, support=support)
    return [
        {
            "source": i,
            "target": j,
            "similarity": float(scores[i, j]),
            "weight": float(weights[i, j]),
        }
        for i, j in links
    ]
