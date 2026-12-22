"""Audit published queue results without requiring the local wheelhouse."""

import json
import unittest
from unittest.mock import patch

from additional_records import package_reviews
from check import HERE
from package_review import cases, greedy, optimum
from package_review_score import summarize


class PackageReview(unittest.TestCase):
    def test_limit_can_change_composition(self):
        # Without a limit three smaller files win. Truncating leaves only ten.
        w = [1, 1, 1, 2]
        v = [5, 5, 5, 9]
        self.assertEqual(optimum(w, v, 3, 4), 15)
        self.assertEqual(optimum(w, v, 3, 2), 14)
        self.assertEqual(greedy(w, v, 3, 2), 10)

    def test_grouping_is_disjoint_and_repeatable(self):
        items = {str(i): [1, 1 + i] for i in range(130)}
        rows = list(cases(items))
        self.assertEqual(rows, list(cases(dict(reversed(list(items.items()))))))
        for pct in (15, 50):
            sub = [x for x in rows if x["percent"] == pct]
            self.assertEqual(len(sub), 8)
            self.assertEqual(
                sorted(v for r in sub for v in r["values"]), list(range(1, 131))
            )

    def test_queue_receipt(self):
        report = json.loads((HERE / "results/q07-package-review.json").read_text())
        for pct in (15, 50):
            rows = [x for x in report["rows"] if x["percent"] == pct]
            summary = report["summary"][str(pct)]
            self.assertEqual(summary, summarize(rows))
            self.assertEqual(summary["verified"], 64)
            self.assertEqual(summary["denied"], 16)
        experiments = list(package_reviews())
        self.assertEqual(len(experiments), 4)
        self.assertEqual(len({x.key for x in experiments}), 4)
        self.assertEqual(len({x.scope.origin for x in experiments}), 1)
        for x in experiments:
            self.assertIn("no_independent_evaluation", x.blockers())
            self.assertEqual(x.decisions.verified, x.scope.eligible)
            self.assertEqual(x.scope.risk, "critical")
        from additional_records import read

        def tamper(path):
            original = read(path)
            if path.name == "q07-package-review.json":
                original["rows"][0]["capped"]["selected"] = 5
            return original

        with (
            patch("additional_records.read", side_effect=tamper),
            self.assertRaises(ValueError),
        ):
            list(package_reviews())
