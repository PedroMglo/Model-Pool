"""Audit the anonymous cancellation contract and the two measured populations."""

import json
import unittest

import reserved_order as order
import reserved_score as scorer
import reserved_trial as trial
from check import HERE, digest
from squad_context import read

from examples.reserved_order import ReviewOrder, support
from examples.reserved_review import ReservedReview
from model_pool_mcp.contracts import ReservedCheck
from model_pool_mcp.rank_bound import check_reservations

SCOPE = "b" * 64


class Reader(unittest.TestCase):
    def setUp(self):
        self.voter = ReservedReview(
            [f"doc{i}" for i in range(20)], ["outside"] * 12 + ["secret"] * 8
        )

    def test_only_prefixes_share_group_numbers(self):
        ranks = [[0, 1, 13, 14], [1, 13, 14, 15]]
        spec = self.voter.inputs(ranks, SCOPE)["rank_fusion"]
        self.assertEqual(spec["protected_groups"], [0, 0, 0, 1])
        self.assertEqual([x["positions"] for x in spec["lists"]], [[0, 1], [1, 13]])
        self.assertNotIn("secret", json.dumps(spec))
        self.assertNotIn("outside", json.dumps(spec))
        full = self.voter.inputs(ranks + [[4]], SCOPE)["rank_fusion"]
        self.assertNotIn("protected_groups", full)
        self.assertNotIn("total_lists", full)
        self.assertEqual(full["lists"][0]["positions"], ranks[0])

    def test_do_not_trust_invalid_scope_or_false_stop(self):
        for ranks in ([[0, 1, 14]], [[0, 1], [1, 12]], [[]]):
            spec = ReservedCheck(**self.voter.inputs(ranks, SCOPE)["rank_fusion"])
            r = check_reservations(spec)

            def stop(result, ranks=ranks):
                return self.voter.should_stop(
                    {"result": result, "status": "ok"}, ranks, SCOPE
                )

            self.assertEqual(stop(r), scorer.conflict(self.voter, ranks))
            for changes in (
                {"scope": "4" * 64},
                {"skip_remaining": not r["skip_remaining"]},
                {"remaining": 3},
                {"ranking": []},
                {"reason": "invalid"},
            ):
                with self.assertRaises(ValueError):
                    stop({**r, **changes})

    def test_refuse_invalid_data_or_early_stop(self):
        for rows in ([], [[1]] * 4, [[1, True]], [[2, 2]], [[20]], [list(range(17))]):
            with self.assertRaises(ValueError):
                self.voter.inputs(rows, SCOPE)
        with self.assertRaisesRegex(ValueError, "Unjustified"):
            scorer.replay(self.voter, [[0, 1]])
        with self.assertRaisesRegex(ValueError, "Continued"):
            scorer.replay(self.voter, [[0, 15], [2]])
        self.assertIsNone(scorer.replay(self.voter, [[0, 1], [1, 13]]))

    def test_order_uses_conflicts_per_price(self):
        policy = ReviewOrder([(8, True, False)] * 48 + [(2, False, True)] * 32)
        self.assertEqual(policy.choose(2), 1)
        self.assertEqual(policy.choose(8), 0)
        self.assertEqual(policy.choose(7), 0)
        self.assertEqual(policy.choose(None, (2, 1)), 1)
        self.assertEqual(policy.choose(None, (1, 2)), 0)
        self.assertEqual(support(self.voter, [0, 1, 13]), 2)
        self.assertEqual(support(self.voter, []), 0)
        with self.assertRaises(ValueError):
            ReviewOrder([])
        with self.assertRaises(ValueError):
            ReviewOrder([(1, 1, 0)])
        for bad in ((1, 0), (-1, 1), (True, 2), (1,)):
            with self.assertRaises(ValueError):
                policy.choose(1, bad)

    def test_lookup_counts(self):
        history = [(1, True, False), (8, False, True), (1, False, False)]
        r = order.prices(ReviewOrder(history), history, (2, 1))
        self.assertEqual(r["minilm"]["units"], 7)
        self.assertEqual(r["minilm"]["queries"], 5)
        self.assertEqual(r["e5"]["units"], 8)
        self.assertEqual(r["conditional"], r["minilm"])

    def test_frozen_sources(self):
        for p in (order.PLAN, trial.PLAN):
            for k, v in read(p)["helpers"].items():
                self.assertEqual(digest(HERE / k), v)
        self.assertEqual(read(order.PLAN)["guard"], digest(trial.PLAN))
        self.assertEqual(
            read(trial.PLAN)["installation"],
            digest(HERE / "results/offline-reservedcheck.json"),
        )
        self.assertEqual(
            read(trial.PLAN)["wheel"],
            read(HERE / "results/rebuilt-reservedcheck.json")["tested"],
        )


class Receipts(unittest.TestCase):
    def test_online(self):
        report = read(HERE / "results/reserved-check.json")
        self.assertFalse(report["promotion"])
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertEqual(set(report["results"]), set(trial.LOCALES))
        passed = True
        for locale, r in report["results"].items():
            self.assertEqual(set(r), set(trial.ARMS))
            n = trial.LOCALES[locale]
            for arm, c in r.items():
                self.assertEqual(c["requests"], n)
                self.assertEqual(c["folds"], 5)
                self.assertEqual(
                    c["vectors"], 2 * n - 2 * c["before_e5"] - c["before_minilm"]
                )
                self.assertEqual(c["fusions"], n - c["before_e5"] - c["before_minilm"])
                self.assertEqual(
                    c["checks"], 2 * n - c["before_e5"] if arm == "mcp" else 0
                )
                self.assertLessEqual(c["proposed"], c["fusions"])
                self.assertLessEqual(c["vectors"], 16 * c["loads"])
                self.assertGreater(c["vectors"], 16 * (c["loads"] - 10))
                self.assertGreater(c["seconds"], 0)
                self.assertLessEqual(
                    c["worker_peak_kib"], trial.vectors.POLICY["max_mib"] * 1024
                )
                passed &= not (
                    c["false_stops"] or c["prior_changes"] or c["full_changes"]
                )
            passed &= all(r["mcp"][k] < r["full"][k] for k in ("seconds", "loads"))
        self.assertIs(report["passed"], passed)

    def test_transfer(self):
        report = read(HERE / "results/reserved-order.json")
        self.assertEqual(report["plan"], digest(order.PLAN))
        self.assertFalse(report["promotion"])
        self.assertEqual(set(report["results"]), set(order.SIZES))
        preserved = better = True
        for name, d in report["results"].items():
            self.assertEqual(d["cases"], order.SIZES[name])
            active = d["cases"] - d["lexical_stops"]
            self.assertEqual(d["guard_calls"], d["cases"] + 2 * active)
            self.assertGreaterEqual(d["proposals"], d["lost"])
            preserved &= d["lost"] == 0
            for a, b in order.COSTS:
                arms = d["prices"][f"{a}:{b}"]
                for r in arms.values():
                    self.assertEqual(r["e5_first"] + r["minilm_first"], active)
                    self.assertTrue(active <= r["queries"] <= 2 * active)
                    self.assertTrue(
                        min(a, b) * r["queries"]
                        <= r["units"]
                        <= max(a, b) * r["queries"]
                    )
                self.assertIn(arms["global"], (arms["e5"], arms["minilm"]))
                if a == b == 1 and name != "banking77":
                    better &= all(
                        arms["conditional"]["units"] < arms[m]["units"]
                        for m in ("e5", "minilm", "global")
                    )
        self.assertIs(report["preserved"], preserved)
        self.assertIs(report["conditional_gain"], preserved and better)
