"""Audit incomplete judgments without assuming missing photos are negative."""

import json
import unittest

from additional_records import title_retrieval
from check import HERE
from title_retrieval_score import bounds, classify


class LinkedTitles(unittest.TestCase):
    def test_partial_judgments(self):
        pair = {"a", "b"}
        self.assertEqual(classify(pair, {"a": 1}), "confirmed")
        self.assertEqual(classify(pair, {"a": 0, "b": 1}), "confirmed")
        self.assertEqual(classify(pair, {"a": 0}), "unknown")
        self.assertEqual(classify(pair, {}), "unknown")
        self.assertEqual(classify(pair, {"a": 0, "b": 0}), "negative")
        with self.assertRaises(ValueError):
            classify(set(), {})

    def test_loss_bounds(self):
        report = bounds({"confirmed": 2, "negative": 1, "unknown": 1, "withheld": 1})
        self.assertEqual(report["precision"], [0.5, 0.75])
        self.assertEqual(report["coverage"], 0.8)
        self.assertEqual(report["cost"]["10"], [11, 21])
        self.assertIsNone(bounds({"withheld": 3})["precision"])
        with self.assertRaises(ValueError):
            bounds({"unlabelled": 2})

    def test_only_joint_bounds(self):
        rows = list(title_retrieval())
        self.assertEqual({r.scope.language for r in rows}, {"pt-PT"})
        self.assertEqual(len(rows), 16)
        self.assertEqual({r.scope.channel for r in rows}, {"joint"})
        self.assertEqual(
            {r.scope.split: r.cases for r in rows}, {"dev": 16, "evaluation": 64}
        )
        self.assertTrue(all(r.decisions is None and r.blockers() for r in rows))
        report = json.loads((HERE / "results/title-retrieval.json").read_text())
        self.assertLessEqual(report["queries_judged"], 80)
        for group in report["splits"].values():
            methods = group["methods"]
            self.assertEqual(methods["withhold"]["withheld"], group["n"])
            self.assertEqual(
                methods["preferred_lexical"]["withheld"], group["escalated"]
            )
            self.assertLessEqual(group["engine_costs"]["peak_kib"], 3500 * 1024)
            self.assertLessEqual(group["engine_costs"]["max"], 120)
            for row in methods.values():
                self.assertEqual(
                    row,
                    bounds(
                        {
                            k: row[k]
                            for k in ("confirmed", "negative", "unknown", "withheld")
                        }
                    ),
                )
