"""Private in-memory retrieval from MCP embed results, one index per representation.

Keep indexes scoped to a single consumer and corpus order. Each position in every
ranking must refer to the same document. Scores here only order review candidates.
"""

import numpy as np

from model_pool_mcp.search import fuse_rankings


def _limit(limit):
    if type(limit) is not int or not 1 <= limit <= 16:
        raise ValueError("Supply one to sixteen candidates")


def _batch(result, role, representation=None):
    if not isinstance(result, dict) or result.get("role") != role:
        raise ValueError("Unexpected embedding role")
    identity = result.get("representation_id")
    if (
        not isinstance(identity, str)
        or not identity.strip()
        or (representation is not None and identity != representation)
    ):
        raise ValueError("Mixed or missing representation")
    d = result.get("dimension")
    rows = result.get("vectors")
    if (
        type(d) is not int
        or d <= 0
        or not isinstance(rows, list)
        or not 1 <= len(rows) <= 16
        or not all(
            isinstance(row, list)
            and len(row) == d
            and all(type(x) in (float, int) for x in row)
            for row in rows
        )
    ):
        raise ValueError("Unexpected embedding shape")
    matrix = np.array(rows, dtype=np.float64)
    if not np.isfinite(matrix).all() or (np.abs(matrix) > 1.0001).any():
        raise ValueError("Invalid embedding")
    norms = np.linalg.norm(matrix, axis=1)
    if (np.abs(norms - 1) > 1e-4).any():
        raise ValueError("Expected unit vectors")
    return identity, matrix / norms[:, None]


class SemanticIndex:
    """Supply consecutive batches of passage results, in stable document order."""

    def __init__(self, batches, *, size):
        if type(size) is not int or size < 1:
            raise ValueError("Expected corpus size")
        parts = []
        identity = None
        count = 0
        for batch in batches:
            identity, rows = _batch(batch, "passage", identity)
            count += len(rows)
            if count > size:
                raise ValueError("Too many passages")
            parts.append(rows)
        if count != size:
            raise ValueError("Incomplete index")
        self.representation_id = identity
        self._passages = np.concatenate(parts)

    def search(self, queries, *, limit=8):
        """Return a list of document positions for each query in an embed result."""
        _limit(limit)
        _, matrix = _batch(queries, "query", self.representation_id)
        scores = matrix @ self._passages.T
        return [np.argsort(-row, kind="stable")[:limit].tolist() for row in scores]


def combine(rankings, *, size, limit=8):
    """Fuse the supplied shortlists, never the vectors. Empty lists cast no votes."""
    _limit(limit)
    if (
        type(size) is not int
        or size <= 0
        or not isinstance(rankings, dict)
        or not 1 <= len(rankings) <= 16
    ):
        raise ValueError("Supply a corpus size and named rankings")
    votes = {}
    width = len(str(size - 1))
    for name, positions in rankings.items():
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(positions, list)
            or len(positions) > 16
            or any(type(i) is not int or not 0 <= i < size for i in positions)
            or len(set(positions)) != len(positions)
        ):
            raise ValueError("Invalid candidate list")
        if positions:
            votes[name] = [str(i).zfill(width) for i in positions]
    if len(votes) < 2:
        return [int(key) for key in next(iter(votes.values()), [])[:limit]]
    return [int(row["id"]) for row in fuse_rankings(votes, limit=limit)]
