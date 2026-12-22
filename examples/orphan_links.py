"""Reconnect detached help entries and implementations for local review.

The caller supplies ordered text and a structured MCP transport. A candidate is
never applied to source. Both sides can contain items with no counterpart.
"""

import time

import numpy as np

from examples.semantic_index import _batch
from model_pool_mcp.assignment import assignment_gaps
from model_pool_mcp.retrieval import lexical


def check_texts(values):
    if (
        not isinstance(values, (tuple, list))
        or not 2 <= len(values) <= 128
        or any(not isinstance(x, str) or not x.strip() for x in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError("Supply 2–128 distinct nonempty entries on each side")


async def similarities(send, capability, descriptions, snippets):
    """send returns each successful MCP result in the order requested."""
    if capability not in ("embed", "embed_code"):
        raise ValueError("Expected text or code embeddings")
    check_texts(descriptions)
    check_texts(snippets)
    space = None
    matrices = []
    for role, values in (("query", descriptions), ("passage", snippets)):
        parts = []
        for start in range(0, len(values), 16):
            texts = values[start : start + 16]
            result = await send(capability, {"texts": texts, "embedding_role": role})
            space, part = _batch(result, role, space)
            if len(part) != len(texts):
                raise ValueError("Partial embedding batch")
            parts.append(part)
        matrices.append(np.concatenate(parts))
    return matrices[0] @ matrices[1].T


def sparse(descriptions, snippets):
    check_texts(descriptions)
    check_texts(snippets)
    return np.array([lexical(q, snippets) for q in descriptions])


def standard(scores):
    """Relative support compared to the other candidates for the same query."""
    x = np.asarray(scores, dtype=float)
    if (
        x.ndim != 2
        or min(x.shape) < 2
        or max(x.shape) > 128
        or not np.isfinite(x).all()
    ):
        raise ValueError("Expected finite scores for both lists")
    scale = x.std(axis=1, keepdims=True)
    return np.divide(
        x - x.mean(axis=1, keepdims=True),
        scale,
        out=np.zeros_like(x),
        where=scale > 1e-10,
    )


def proposals(matrix, deadline):
    """A stable assignment must also win independently in both directions."""

    def check():
        if time.monotonic() >= deadline:
            raise TimeoutError("Link review deadline reached")

    check()
    gains = np.rint(np.maximum(standard(matrix), 0) * 1_000_000).astype(np.int64)
    gaps = assignment_gaps(gains.tolist(), check)
    result = {}
    for (i, j), gap in gaps.items():
        score = gains[i, j]
        if gap > 0 and (gains[i] >= score).sum() == (gains[:, j] >= score).sum() == 1:
            result[i] = j
    check()
    return result


def reconcile(left, right, deadline):
    """Only keep links independently supported by both representations."""
    if np.shape(left) != np.shape(right):
        raise ValueError("Use the same order and population for both encoders")
    first = proposals(left, deadline)
    second = proposals(right, deadline)
    matches = {i: j for i, j in first.items() if second.get(i) == j}
    return {
        "links": matches,
        "review": [i for i in range(len(left)) if i not in matches],
        "conflicts": [i for i, j in first.items() if i in second and second[i] != j],
    }
