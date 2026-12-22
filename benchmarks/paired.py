"""Descriptive v1 cluster bootstrap for a pooled rate or paired difference."""

import random
from collections import defaultdict


def interval(rows):
    """Sum numerators and denominators by independent unit before resampling."""
    totals = defaultdict(lambda: [0.0, 0])
    for unit, value, count in rows:
        if count <= 0:
            raise ValueError("Nonpositive denominator")
        totals[unit][0] += value
        totals[unit][1] += count
    if len(totals) < 2:
        return None
    pairs = [totals[k] for k in sorted(totals)]
    rng = random.Random(20261218)
    samples = []
    for _ in range(2000):
        scores, n = zip(*rng.choices(pairs, k=len(pairs)), strict=True)
        samples.append(sum(scores) / sum(n))
    samples.sort()
    return [samples[49], samples[1949]]


def paired(rows):
    """Larger scores are better. Each input is (unit, control, candidate)."""
    differences = [(k, b - a, 1) for k, a, b in rows]
    if not differences:
        return None
    return {
        "n": len(differences),
        "units": len({k for k, _, _ in differences}),
        "improved": sum(d > 0 for _, d, _ in differences),
        "worse": sum(d < 0 for _, d, _ in differences),
        "unchanged": sum(d == 0 for _, d, _ in differences),
        "delta": sum(d for _, d, _ in differences) / len(differences),
        "interval": interval(differences),
    }
