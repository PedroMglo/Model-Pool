"""Bounded one-to-one assignment with explicit abstention and exchange costs."""

from .native import require


def _maximize(weights, check):
    """Shortest augmenting paths for the square minimum-cost problem (-weight)."""
    size = len(weights)
    # Column zero starts each augmenting path. The other indices are one-based.
    owner = [0] * (size + 1)
    row_price = [0] * (size + 1)
    col_price = [0] * (size + 1)
    for start in range(1, size + 1):
        check()
        owner[0] = start
        current = 0
        via = [0] * (size + 1)
        slack = [float("inf")] * (size + 1)
        visited = [False] * (size + 1)
        while owner[current]:
            visited[current] = True
            row = owner[current]
            cost = weights[row - 1]
            next_col = 0
            for j in range(1, size + 1):
                if visited[j]:
                    continue
                reduced = -cost[j - 1] - row_price[row] - col_price[j]
                if reduced < slack[j]:
                    slack[j], via[j] = reduced, current
                if slack[j] < slack[next_col]:
                    next_col = j
            delta = slack[next_col]
            for j in range(size + 1):
                if visited[j]:
                    row_price[owner[j]] += delta
                    col_price[j] -= delta
                else:
                    slack[j] -= delta
            current = next_col
        while current:
            owner[current] = owner[via[current]]
            current = via[current]
    columns = [0] * size
    for j, i in enumerate(owner[1:]):
        columns[i - 1] = j
    return columns


def assignment_gaps(gains, check):
    """Return each positive link and the loss of the best solution without it.

    A zero edge can always be discarded. Padding with zeroes therefore extends
    any partial matching to a permutation without forcing an accepted link.
    """
    height, width = len(gains), len(gains[0]) if gains else 0
    size = max(height, width)
    require(0 < height * width <= 16384 and size <= 256, "input_limit")
    require(
        all(
            len(row) == width and all(type(x) is int and x >= 0 for x in row)
            for row in gains
        ),
        "invalid_input",
    )
    square = [list(row) + [0] * (size - width) for row in gains]
    square.extend([[0] * size for _ in range(size - height)])
    columns = _maximize(square, check)
    require(sorted(columns) == list(range(size)), "invalid_assignment")
    # Edge i -> k asks row i to take row k's chosen column. Any alternative
    # permutation decomposes into cycles. A negative cycle disproves optimality.
    edges = [
        [row[own] - row[c] for c in columns]
        for row, own in zip(square, columns, strict=True)
    ]
    shortest = [row.copy() for row in edges]
    for k, via in enumerate(shortest):
        check()
        for i, row in enumerate(shortest):
            if k == i:
                continue
            offset = row[k]
            for j, step in enumerate(via):
                alternative = offset + step
                row[j] = min(row[j], alternative)
    require(all(row[i] == 0 for i, row in enumerate(shortest)), "invalid_assignment")
    result = {}
    for i, j in enumerate(columns):
        benefit = square[i][j]
        if benefit:
            # Dropping the edge alone is another legal alternative.
            gap = benefit
            for k, cost in enumerate(edges[i]):
                if k != i:
                    gap = min(gap, cost + shortest[k][i])
            result[i, j] = gap
    return result
