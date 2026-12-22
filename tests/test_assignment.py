"""Cross-check the production optimizer against exhaustive partial matches."""

import unittest
from itertools import product
from unittest.mock import patch

from model_pool_mcp.assignment import assignment_gaps
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.search import _cascade_pairs


def oracle(weights):
    n, m = len(weights), len(weights[0])
    options = []
    for cols in product(range(-1, m), repeat=n):
        pairs = {(i, j) for i, j in enumerate(cols) if j >= 0}
        if len({j for _, j in pairs}) == len(pairs):
            options.append((sum(weights[i][j] for i, j in pairs), pairs))
    best = max(v for v, _ in options)
    required = set.intersection(*(pairs for v, pairs in options if v == best))
    return best, {
        pair: best - max(v for v, pairs in options if pair not in pairs)
        for pair in required
    }


class Assignment(unittest.TestCase):
    def test_partial_permutations(self):
        for n, m in product(range(1, 4), repeat=2):
            for raw in product(range(2 if n * m == 9 else 3), repeat=n * m):
                a = [raw[i : i + m] for i in range(0, n * m, m)]
                score, mandatory = oracle(a)
                result = assignment_gaps(a, lambda: None)
                self.assertEqual(len(result), len({i for i, j in result}))
                self.assertEqual(len(result), len({j for i, j in result}))
                self.assertEqual(sum(a[i][j] for i, j in result), score)
                self.assertTrue(all(a[i][j] for i, j in result))
                self.assertEqual(
                    {pair: loss for pair, loss in result.items() if loss}, mandatory
                )

    def test_optimality_check(self):
        with (
            patch("model_pool_mcp.assignment._maximize", return_value=[0, 1]),
            self.assertRaises(PoolError) as err,
        ):
            assignment_gaps([[2, 3], [3, 2]], lambda: None)
        self.assertEqual(err.exception.code, "invalid_assignment")

    def test_limits_and_cancellation(self):
        for a in (
            [],
            [[]],
            [[0], [1, 2]],
            [[-1]],
            [[True]],
            [[0] * 257],
            [[0] * 129] * 129,
        ):
            with self.assertRaises(PoolError):
                assignment_gaps(a, lambda: None)
        for stop in (1, 3):
            ticks = iter(range(stop))
            with self.assertRaises(StopIteration):
                assignment_gaps([[2, 1], [1, 2]], ticks.__next__)

    def test_conflicts_and_instability(self):
        a, b = [[1, 0], [0, 1]], [[0, 1], [1, 0]]
        self.assertEqual(
            _cascade_pairs(a, b, a, assignment={(0, 0): 90000}), (set(), set(), 2)
        )
        close = [[0.8, 0.79], [0.79, 0.8]]
        alt = [[0.79, 0.8], [0.8, 0.79]]
        for other, loss, accept in (
            (close, 0, False),
            (close, 1, True),
            (alt, 39999, False),
            (alt, 40000, True),
        ):
            _, added, _ = _cascade_pairs(close, other, close, assignment={(0, 0): loss})
            self.assertEqual(bool(added), accept)
