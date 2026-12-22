"""Audit published transitions and replay decisions without private Snips data."""

import json
import unittest

import snips_records as source
from check import HERE, digest
from clinc_transfer import group
from snips_score import quality
from snips_trial import decide, prepare

from examples.example_vote import ExampleVote
from model_pool_mcp.open_set import open_set


class Snips(unittest.TestCase):
    def test_reference(self):
        plan = json.loads(source.PLAN.read_text())
        result = json.loads(source.SOURCE.read_text())
        pairs = group(source.entries(plan, result))
        self.assertEqual(len(pairs), 5)
        for k, (a, b) in pairs.items():
            r = result["views"]["all"]["quality"][k.removeprefix("snips.")]
            self.assertEqual(a.scope.universe, 700)
            self.assertEqual((a.cases, b.cases), (600, 100))
            self.assertTrue(a.blockers() and b.blockers())
            for price in (1, 10, 50):
                report = open_set(a, b, price)
                self.assertEqual(report["loss"]["total"], r["loss"][str(price)])
                self.assertEqual(report["pooled"]["precision"], r["precision"])
                self.assertEqual(report["pooled"]["coverage"], r["coverage"])

    def test_reject_modified(self):
        plan = json.loads(source.PLAN.read_text())
        for keys in (
            ("costs", "adaptive", "query_batches"),
            ("costs", "e5", "embedding", "by_model", "e5-small", "query", "loads"),
            ("views", "disjoint", "quality", "pair", "false_outside"),
            ("views", "all", "paired", "pair-mini", "introduced"),
            ("views", "all", "paired", "adaptive-pair", "recovered"),
        ):
            saved = json.loads(source.SOURCE.read_text())
            part = saved
            for key in keys[:-1]:
                part = part[key]
            part[keys[-1]] += 1
            with self.assertRaises(ValueError):
                list(source.entries(plan, saved))

    def test_early_stop_and_conflict(self):
        docs = [f"cat {i}" for i in range(8)] + [f"dog {i}" for i in range(8)]
        voter = ExampleVote(docs, ["cat"] * 8 + ["dog"] * 8)
        lexical, pending, parts = prepare("adaptive", docs, voter, ["cat", "fish"])
        self.assertEqual(pending, [1])
        self.assertEqual(parts["query"], {1: "fish"})
        self.assertEqual(
            decide(
                voter,
                "adaptive",
                lexical,
                {1: []},
                {"1": {"rank": list(range(8, 16))}},
                2,
            ),
            [["cat", "unanimous"], ["dog", "unanimous"]],
        )
        self.assertEqual(
            decide(
                voter,
                "adaptive",
                {0: [0, 1, 2, 3, 4, 8, 9, 10]},
                {0: []},
                {"0": {"rank": list(range(8, 16))}},
                1,
            ),
            [[None, "conflict"]],
        )
        with self.assertRaises(ValueError):
            decide(
                voter, "adaptive", lexical, {0: []}, {"0": {"rank": list(range(8))}}, 1
            )

    def test_gates(self):
        self.assertTrue(quality(["correct"] * 98 + ["unsupported"] * 2)["passes"])
        self.assertFalse(quality(["correct"] * 98 + ["unsupported"] * 3)["passes"])
        self.assertFalse(quality(["correct"] * 29 + ["outside"] * 71)["passes"])
        self.assertIsNone(quality(["outside", "miss"])["precision"])

    def test_shift_choices(self):
        info = json.loads((HERE / "results/review-shift.json").read_text())
        self.assertFalse(info["promotion"])
        self.assertEqual(info["adapter"], digest(HERE / "review_shift.py"))
        self.assertEqual(
            info["implementation"],
            digest(HERE.parent / "src/model_pool_mcp/review_selection.py"),
        )
        self.assertEqual(len(info["populations"]), 8)
        for series in info["populations"].values():
            self.assertEqual(set(series), {"1", "10", "50"})
            for runs in series.values():
                last = set(runs["observed"]["eligible"])
                for key in ("20", "40", "60"):
                    current = set(runs[key]["eligible"])
                    self.assertLessEqual(current, last)
                    self.assertIn(runs[key]["choice"], current if current else {None})
                    last = current
