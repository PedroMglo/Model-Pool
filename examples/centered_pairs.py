"""Experimental matching of two passage indexes. Suggestions for human review."""

import math

import numpy as np


def cosine(left, right, *, centered):
    """Keep languages separate and reject degenerate residuals."""

    def unit(batch):
        x = np.asarray(batch, dtype=np.float64)
        if (
            x.ndim != 2
            or not 2 <= len(x) <= 128
            or not x.shape[1]
            or not np.isfinite(x).all()
        ):
            raise ValueError("Invalid passage batch")
        n = np.linalg.norm(x, axis=1)
        if (np.abs(n - 1) > 1e-4).any():
            raise ValueError("Expected normalized vectors")
        x = x / n[:, None]
        if centered:
            x = x - x.mean(axis=0)
            n = np.linalg.norm(x, axis=1)
            if (n < 1e-10).any():
                raise ValueError("Degenerate centered passage")
            x = x / n[:, None]
        return x

    a, b = unit(left), unit(right)
    return (a @ b.T).clip(-1, 1)


def evidence(scores, *, power):
    """Unique mutual winners. Compare each to the strongest competing endpoint."""
    if power not in (0, 0.5, 1):
        raise ValueError("Invalid distance normalization")
    m = np.asarray(scores, dtype=np.float64)
    if (
        m.ndim != 2
        or min(m.shape) < 2
        or max(m.shape) > 128
        or not np.isfinite(m).all()
        or (np.abs(m) > 1).any()
    ):
        raise ValueError("Invalid cosine matrix")
    rows = m.argmax(axis=1)
    cols = m.argmax(axis=0)
    forward = np.sort(m, axis=1)[:, -2]
    reverse = np.sort(m, axis=0)[-2, :]
    separation = {}
    for i, raw in enumerate(rows):
        j = int(raw)
        if cols[j] != i:
            continue
        rival = float(max(forward[i], reverse[j]))
        best = float(m[i, j])
        if best - rival > 1e-12:
            separation[i, j] = 1 - (1 - best) / (1 - rival) ** power

    # Fixed denominator. A proposal's own strength never counts as peer support.
    neighbors = math.ceil(max(m.shape) / 5)
    ordered = sorted(separation, key=separation.get, reverse=True)
    top = ordered[:neighbors]
    mass = math.fsum(max(0, separation[k]) for k in top)
    replacement = (
        max(0, separation[ordered[neighbors]]) if len(ordered) > neighbors else 0
    )
    return {
        k: (
            weight,
            (mass - max(0, weight) + replacement if k in top else mass) / neighbors,
        )
        for k, weight in separation.items()
    }


def decide(pairs, *, floor, bonus, threshold):
    """Leave a pair unassigned if its own score or supported score is too low."""
    if not all(math.isfinite(x) and x >= 0 for x in (floor, bonus, threshold)):
        raise ValueError("Invalid matching rule")
    return {
        key
        for key, (own, others) in pairs.items()
        if own >= floor and own + bonus * others >= threshold
    }


def match(spaces, *, weights, centered, power, floor, bonus, threshold):
    """One (left, right) per model, in identical passage order across models."""
    if (
        not weights
        or not all(type(w) is int and w > 0 for w in weights.values())
        or sum(weights.values()) != 100
    ):
        raise ValueError("Expected positive percentages")
    scores = None
    for name, w in weights.items():
        matrix = cosine(*spaces[name], centered=centered) * w / 100
        if scores is not None and scores.shape != matrix.shape:
            raise ValueError("Mismatched lists")
        scores = matrix if scores is None else scores + matrix
    proof = evidence(scores.clip(-1, 1), power=power)
    return decide(proof, floor=floor, bonus=bonus, threshold=threshold)
