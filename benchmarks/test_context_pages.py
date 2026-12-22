import unittest

import context_pages as trial
from check import HERE, digest
from mmlong_rank import read

from examples.source_search import SourceSearch


class SourceScope(unittest.TestCase):
    def test_only_matching_passages(self):
        index = SourceSearch(["alpha", "beta", "alpha"], ["x", "x", "y"])
        self.assertEqual(index.search("missing"), [])
        self.assertEqual(index.search("beta"), [1])
        self.assertEqual(index.search("alpha beta", limit=1), [1])
        self.assertEqual(index.search("alpha"), [2, 0])

    def test_bad_groups_and_limits(self):
        for passages, groups in (
            ([], []),
            (["text"], []),
            ([" "], ["a"]),
            (["a"], [1]),
        ):
            with self.assertRaises(ValueError):
                SourceSearch(passages, groups)
        index = SourceSearch(["a"], ["a"])
        for limit in (17, 0, False):
            with self.assertRaises(ValueError):
                index.search("a", limit=limit)

    def test_changes_are_paired_by_document(self):
        cases = [
            ("x", {1, 2}, {"local": [1, 3], "context": [1, 2]}),
            ("y", {4}, {"local": [4], "context": [5]}),
            ("y", set(), {"local": [], "context": [2]}),
        ]
        result = trial.compare(cases, "local")
        self.assertEqual(
            (result["shared"], result["lost"], result["gained"]), (1, 1, 1)
        )
        self.assertEqual(result["recall"]["delta"], -0.25)
        self.assertEqual(trial.summary(cases, "context")["unsupported_lists"], 1)

    def test_receipt(self):
        self.assertEqual(read(trial.PLAN), trial.plan())
        report = read(HERE / "results/context-pages.json")
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertFalse(report["promotion"])
        self.assertLessEqual(report["seconds"], trial.plan()["seconds"])
        self.assertLessEqual(report["peak_kib"], trial.plan()["peak_kib"])
        self.assertEqual(report["methods"]["original"]["found"], 686)
        for k, r in report["comparisons"].items():
            self.assertEqual(r["recall"]["n"], 845)
            self.assertEqual(r["shared"] + r["lost"], report["methods"][k]["found"])
            self.assertEqual(
                r["shared"] + r["gained"], report["methods"]["context"]["found"]
            )
            self.assertAlmostEqual(
                r["recall"]["delta"],
                report["methods"]["context"]["mean_recall"]
                - report["methods"][k]["mean_recall"],
            )
