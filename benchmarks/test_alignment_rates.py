"""An overall hit rate cannot hide a failed or missing application."""

import json
import unittest

import alignment_rates as rates


class Ratios(unittest.TestCase):
    def test_denominators(self):
        for rows in ([("only", 1, 1)], [("a", 0, 0), ("b", 1, 1)]):
            rate = rates.ratio(rows)
            self.assertEqual(rate["value"], 1)
            self.assertIsNone(rate["interval"])
        self.assertIsNone(rates.ratio([("absent", 0, 0)])["value"])
        with self.assertRaises(ValueError):
            rates.ratio([("a", 2, 1)])

    def test_macro_failure(self):
        def row(n, hits):
            return {
                "eligible": 100,
                "targets": 100,
                "accepted": n,
                "correct": hits,
                "false_links": n - hits,
                "failed_rows": 0,
                "false_on_missing": 0,
                "precision": hits / n if n else None,
                "coverage": n / 100,
                "recall": hits / 100,
                "seconds": 0.5,
            }

        groups = {
            k: {"methods": {"test": r}}
            for k, r in (
                ("few", row(5, 4)),
                ("many", row(100, 100)),
                ("none", row(0, 0)),
            )
        }
        result = rates.aggregate(groups, "test")
        self.assertTrue(result["masked_precision_failure"])
        self.assertEqual(result["below_precision"], ["few"])
        self.assertEqual(result["no_acceptance"], ["none"])
        self.assertIsNone(result["precision"]["interval"])
        self.assertIsNotNone(result["coverage"]["interval"])

    def test_published(self):
        data = json.loads((rates.ROOT / "alignment-rates.json").read_text())
        self.assertEqual(data, rates.report())
        rows = data["studies"]["adaptive"]
        for key in ("results", "stress"):
            arm = rows[key]["adaptive"]
            self.assertTrue(arm["masked_precision_failure"])
            self.assertEqual(arm["below_precision"], ["gnome-clocks"])
            self.assertLess(arm["precision"]["interval"][0], 0.98)
        self.assertEqual(
            data["studies"]["distractors"]["eligibility"]["numerator"], 189
        )

    def test_overlap_views(self):
        rows = rates.summarize("overlap")
        self.assertNotIn("eligibility", rows)
        for tag, n in (("partial", 185), ("disjoint", 109)):
            population = rows["eligibility_by_view"][tag]
            self.assertEqual(
                (population["numerator"], population["denominator"]), (n, 330)
            )
            for arm in rows[tag].values():
                self.assertEqual(arm["coverage"]["denominator"], n)
                self.assertEqual(
                    arm["recall"]["denominator"], 150 if tag == "partial" else 0
                )
                if tag == "disjoint":
                    self.assertIsNone(arm["recall"]["value"])
                    self.assertIsNone(arm["recall"]["interval"])
                    self.assertIsNone(arm["ms_per_correct"])
                    self.assertEqual(arm["false_rate_on_missing"], arm["coverage"])
