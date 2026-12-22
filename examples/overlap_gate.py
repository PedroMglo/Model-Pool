"""Stress proposed translations by removing first choices from a shared index.

For review only. The scores are relative assignment weights, never a calibrated
probability of a translation existing. The caller must align the row order of
the supplied encoder spaces before calling this module.
"""

import math

import numpy as np

from examples.balanced_pairs import allocate, decide, similarity


def alternatives(spaces, *, first_weight):
    """Compare local allocations before and after hiding mutual majorities."""
    scores = similarity(spaces, first_weight=first_weight)
    weights = allocate(scores, null=0.4, temperature=0.06, balanced=False)
    initial = decide(weights, threshold=0.500001, support=0)
    # Removing a link leaves both endpoints free to seek another partner.
    # Mask all first choices at once so a rival can compete on either side.
    affinity = np.exp((scores - 0.4) / 0.06)
    for i, j in initial:
        affinity[i, j] = 0
    rivals = affinity / np.maximum(
        1 + affinity.sum(axis=1, keepdims=True), 1 + affinity.sum(axis=0)
    )
    left = rivals.max(axis=1)
    right = rivals.max(axis=0)
    return scores.shape, [
        (i, j, float(weights[i, j]), float(max(left[i], right[j]))) for i, j in initial
    ]


def propose(spaces, *, first_weight, threshold, penalty, support):
    """Report low support explicitly. No returned proposal implies no decision."""
    if not all(
        type(x) in (float, int) and math.isfinite(x)
        for x in (threshold, penalty, support)
    ) or not (0.500001 <= threshold <= 1 and 0 <= penalty <= 1 and 0 <= support <= 1):
        raise ValueError("Invalid gate")
    shape, items = alternatives(spaces, first_weight=first_weight)
    eligible = [
        {"source": i, "target": j, "weight": w, "alternative": a}
        for i, j, w, a in items
        if w - penalty * a >= threshold
    ]
    required = math.ceil(support * max(shape))
    enough = len(eligible) >= max(1, required)
    return {
        "status": "review" if enough else "abstain",
        "reason": None if enough else "insufficient_support",
        "eligible": len(eligible),
        "required": max(1, required),
        "links": eligible if enough else [],
    }
