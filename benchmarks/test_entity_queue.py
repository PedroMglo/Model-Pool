"""Verify equal effort and no automatic use of review proposals."""

import json
import unittest

import entity_queue as experiment
from check import HERE, digest

from examples.entity_queue import suggestions


class ReviewQueue(unittest.TestCase):
    def setUp(self):
        self.terms = {("B", "place"), ("C", "place")}
        self.rows = [
            (
                "A B C",
                [],
                [(0, 1, "place"), (2, 3, "place"), (4, 5, "place")],
                self.terms,
            ),
            ("C A", [], [(0, 1, "place"), (2, 3, "place")], self.terms),
        ]

    def test_limit_order_and_spread(self):
        for strategy, expected in (
            ("source", [(0, 0), (0, 2)]),
            ("supported", [(0, 2), (0, 4)]),
            ("spread", [(0, 2), (1, 0)]),
        ):
            take = suggestions(self.rows, limit=2, priority=strategy)
            self.assertEqual([(r["row"], r["span"][0]) for r in take], expected)
            self.assertEqual(
                take, suggestions(self.rows, limit=20, priority=strategy)[:2]
            )
            self.assertTrue(all(set(r) == {"row", "span", "supported"} for r in take))

    def test_agreement_and_conflict_are_excluded(self):
        spans = [(0, 1, "place"), (2, 3, "name")]
        text, _, entries, terms = self.rows[0]
        result = suggestions([(text, spans, entries, terms)], limit=50)
        self.assertEqual(
            result, [{"row": 0, "span": (4, 5, "place"), "supported": True}]
        )
        self.assertEqual(len(spans), 2)

    def test_budget_and_unknown_priority(self):
        for x in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                suggestions([], limit=x)
        with self.assertRaises(ValueError):
            suggestions([], limit=1, priority="gold")
        self.assertEqual(suggestions(None, limit=0), [])

    def test_no_credit_for_broken_answers(self):
        gold = [{(0, 1, "place"), (2, 3, "place")}]
        rows = [("A B C", [[0, 1, "place"]], self.rows[0][2], self.terms)]
        chosen = suggestions(rows, limit=2)
        result = experiment.outcome(rows, gold, chosen)
        self.assertEqual(result["correct"], 1)
        self.assertEqual(result["restored"], 0)
        self.assertEqual(result["perfect_reviewer"], 1)
        with self.assertRaisesRegex(ValueError, "Duplicate proposal"):
            experiment.outcome(rows, gold, chosen + chosen)

    def test_equal_budgets_in_english_replay(self):
        data = json.loads((HERE / "results/entity-queue-en.json").read_text())
        self.assertEqual(experiment.plan(), json.loads(experiment.PLAN.read_text()))
        self.assertEqual(data["plan"], digest(experiment.PLAN))
        self.assertEqual(data["source"], digest(experiment.ENGLISH))
        self.assertFalse(data["promotion"])
        self.assertEqual(sum(r["available"] for r in data["sections"].values()), 496)
        for rate, totals in data["totals"].items():
            for name, metrics in totals.items():
                for k, v in metrics.items():
                    self.assertEqual(
                        v,
                        sum(
                            section["budgets"][rate][name][k]
                            for section in data["sections"].values()
                        ),
                    )
        for section in data["sections"].values():
            for rate, policies in section["budgets"].items():
                limit = min(
                    section["available"], int(rate) * section["sentences"] // 100
                )
                self.assertEqual(set(policies), set(experiment.PRIORITIES))
                for result in policies.values():
                    self.assertEqual(result["proposed"], limit)
                    self.assertEqual(result["correct"] + result["wrong"], limit)
                    self.assertLessEqual(result["restored"], result["perfect_reviewer"])
                    self.assertLessEqual(result["perfect_reviewer"], result["rows"])
