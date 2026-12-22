"""Audit the read-only media planning consumer from published aggregates."""

import json
import unittest
from unittest.mock import patch

import additional_records as ledger
from archive_budget import FILES, exhaustive
from check import HERE


class ArchiveBudget(unittest.TestCase):
    def test_population(self):
        experiments = list(ledger.archive_budget())
        self.assertEqual(len(experiments), 6)
        for cap, n in [("media_info", 382), ("optimize_selection", 99)]:
            group = [r for r in experiments if r.scope.capability == cap]
            self.assertEqual({r.scope.origin for r in group}, set(FILES))
            self.assertEqual(sum(r.cases for r in group), n)
            for record in group:
                self.assertEqual(record.blockers(), ["no_independent_evaluation"])
                self.assertEqual(record.decisions.correct, record.cases)
                if cap == "optimize_selection":
                    self.assertEqual(record.scope.risk, "critical")
                    self.assertEqual(record.decisions.verified, record.cases)

    def test_gain_and_corruption(self):
        data = json.loads((HERE / "results/archive-budget.json").read_text())
        results = data["results"]
        self.assertEqual(sum(g["comparison"]["wins"] for g in results.values()), 79)
        self.assertEqual(sum(g["comparison"]["losses"] for g in results.values()), 0)
        results["ami"]["audit"][0]["optimum"] = -1
        with (
            patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
            self.assertRaisesRegex(ValueError, "Archive outcomes"),
        ):
            list(ledger.archive_budget())

    def test_reference(self):
        self.assertEqual(exhaustive([3, 5, 5], [5, 8, 8], 10), 16)
        self.assertEqual(exhaustive([3, 5, 5], [5, 8, 8], 2), 0)
        self.assertEqual(exhaustive([3, 5, 5], [5, 8, 8], 13), 21)
        with self.assertRaises(ValueError):
            exhaustive([1] * 13, [5] * 13, 5)
