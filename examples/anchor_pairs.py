"""Compare bilingual passages by their geometry relative to agreed pairs.

Consumer-side suggestions only. Supply one pair of normalized passage matrices
per model in the same row order. Never compare vectors across encoders.
"""

import numpy as np

from examples.centered_pairs import cosine, decide, evidence


def neighbourhood(left, right, anchors):
    """Cosine between similarity profiles, dropping both endpoints of each test."""
    n, m = len(left), len(right)
    if not 8 <= len(anchors) <= min(n, m):
        raise ValueError("Insufficient independent neighbours")
    rows, cols = zip(*anchors, strict=True)
    for ids, size in ((rows, n), (cols, m)):
        if len(set(ids)) != len(ids) or any(
            type(i) is not int or not 0 <= i < size for i in ids
        ):
            raise ValueError("Expected distinct in-range anchor endpoints")

    # Mask a row's own anchor. The dot product now omits both endpoints.
    # Each norm must also omit the counterpart's anchor, even on a mismatch.
    def profiles(batch, indices):
        within = cosine(batch, batch, centered=True)
        np.fill_diagonal(within, 0.0)
        return within[:, indices]

    def norms(profiles, excluded, size):
        squares = profiles * profiles
        totals = np.repeat(squares.sum(axis=1, keepdims=True), size, axis=1)
        totals[:, excluded] -= squares
        return np.maximum(totals, 0)

    a, b = profiles(left, rows), profiles(right, cols)
    denom = np.sqrt(norms(a, cols, m) * norms(b, rows, n).T)
    return np.divide(a @ b.T, denom, out=np.zeros((n, m)), where=denom > 1e-10).clip(
        -1, 1
    )


def scores(spaces, *, weight):
    """Equal vote per encoder. No two-model agreement is implied for singles."""
    if (
        len(spaces) not in (1, 2)
        or type(weight) not in (int, float)
        or not 0 <= weight <= 0.5
    ):
        raise ValueError("Expected one or two spaces and a bounded weight")
    matrices = [cosine(*space, centered=True) for space in spaces]
    if len({s.shape for s in matrices}) != 1:
        raise ValueError("Incompatible lists")
    base = sum(matrices) / len(matrices)
    if not weight:
        return base, []
    supported = [
        {pair for pair, (gap, _) in evidence(matrix, power=1).items() if gap >= 0.25}
        for matrix in matrices
    ]
    anchors = sorted(set.intersection(*supported))
    if len(anchors) < 8:
        return base, anchors
    profile = sum(neighbourhood(a, b, anchors) for a, b in spaces) / len(spaces)
    return ((1 - weight) * base + weight * profile).clip(-1, 1), anchors


def propose(spaces, *, weight, floor, bonus, threshold):
    """Return mutually preferred pairs and all context pairs used for scoring."""
    matrix, anchors = scores(spaces, weight=weight)
    links = decide(
        evidence(matrix, power=1), floor=floor, bonus=bonus, threshold=threshold
    )
    return sorted(links), anchors if len(anchors) >= 8 else []
