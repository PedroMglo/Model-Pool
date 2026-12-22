"""Cross-check every reported cost interval against direct integer losses."""

import json
import unittest
from fractions import Fraction
from itertools import product

from alert_cost import BASE, frontier, report


def best_at(bounds, w):
    return {
        method
        for method, (lo, hi) in bounds.items()
        if Fraction(lo) <= w and (hi is None or w <= Fraction(hi))
    }


class LossTest(unittest.TestCase):
    def test_equal_slopes_ties_and_singletons(self):
        rows = {
            "first": (0, 4),
            "equal": (0, 4),
            "dominated": (1, 4),
            "touch": (1, 2),
            "last": (2, 0),
        }
        bounds = frontier(rows)
        self.assertNotIn("dominated", bounds)
        self.assertEqual(bounds["first"], bounds["equal"])
        self.assertEqual(bounds["touch"], ["1/2", "1/2"])
        self.assertEqual(bounds["last"], ["1/2", None])

    def test_exhaustive_envelopes(self):
        for terms in product(product(range(3), repeat=2), repeat=3):
            methods = dict(enumerate(terms))
            bounds = frontier(methods)
            for w in (0, Fraction(1, 3), Fraction(1, 2), 1, 2, 3):
                losses = [a + w * b for a, b in terms]
                self.assertEqual(
                    best_at(bounds, w),
                    {i for i, x in enumerate(losses) if x == min(losses)},
                )

    def test_published(self):
        data = report()
        self.assertEqual(data, json.loads((BASE / "q03-cost.json").read_text()))
        groups = data["groups"]
        self.assertEqual(sum(r["series"] for r in groups.values()), 275)
        evaluation = []
        for key, row in groups.items():
            origin, _, split = key.split("/")
            self.assertEqual(origin == "NAB", split.startswith("replay-"))
            if split == "evaluation":
                evaluation.append(row)
            self.assertEqual(row["loss_terms"]["silent"], [0, row["events"]])
            for w in [1, 5, 20, 100, 1000]:
                loss = {k: a + w * b for k, (a, b) in row["loss_terms"].items()}
                self.assertEqual(
                    best_at(row["optimal_intervals"], w),
                    {k for k, v in loss.items() if v == min(loss.values())},
                )
        self.assertEqual(len(evaluation), 19)
        self.assertEqual(sum(g["series"] for g in evaluation), 222)
        self.assertEqual(
            sum("silent" in best_at(g["optimal_intervals"], 20) for g in evaluation), 15
        )
