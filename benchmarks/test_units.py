"""Audit the fixed perturbation, masks and one-way veto without loading text."""

import unittest

import units_score as s
import units_trial as t
from check import HERE, LOCK, digest
from units_read import select


class UnitAudit(unittest.TestCase):
    def test_inventory(self):
        counts, rows = select(
            [("2 kg", "2kg"), ("one", "1"), ("2 m", ""), ("3 cm", "A"), ("3 cm", "B")]
        )
        self.assertEqual(
            counts,
            {"total": 5, "retained": 1, "no_measure": 1, "missing": 1, "repeated": 2},
        )
        self.assertEqual(rows, [("2 kg", "2kg")])

    def test_minimal_change(self):
        self.assertEqual(t.alteration("10 kg and 2%", "2% ou 10 kg"), "3% ou 10 kg")
        for a, b in (
            ("9%", "5%"),
            ("9 kg", "9 g"),
            ("9 cm", "1.9 cm"),
            ("1/2 m", "2 m"),
            ("5%", "-5%"),
        ):
            self.assertIsNone(t.alteration(a, b))

    def test_changed_destinations_are_unavailable(self):
        item = {
            "views": {"changed": [["2 kg", "1 m"], ["1 m", "3 kg"]]},
            "order": [1, 0],
            "i": 0,
            "changed": [0],
        }
        rows = {}
        for arm in t.ARMS:
            n = 2 if arm.startswith("consensus") else 1
            row = {
                "links": [[0, 1], [1, 0]],
                "steps": 2 * n + 1,
                "loads": 2 * n,
                "peak": 100,
                "seconds": 1.0,
                "parity": 0,
                "denials": 2,
            }
            if arm.endswith(".guard"):
                row["links"] = [[1, 0]]
                row["audit"] = {
                    "proposals": 2,
                    "compared": 2,
                    "uncompared": 0,
                    "conflicts": [
                        {"source_line": 1, "target_line": 2, "dimensions": ["mass"]}
                    ],
                }
            rows[arm] = row
        totals = s.block(item, "changed", rows)
        a = totals["methods"][s.PRIMARY]
        self.assertEqual(
            (a["correct"], a["wrong"], a["available"], a["missed"]), (1, 0, 1, 0)
        )
        self.assertEqual(totals["effects"][t.NAMES[0]]["prevented"], 1)
        rows[s.PRIMARY]["links"] = [[0, 0]]
        with self.assertRaises(ValueError):
            s.block(item, "changed", rows)

    def test_no_reassignment_or_estimated_coverage(self):
        base = {"links": [[0, 1]], "steps": 3, "loads": 2}
        guard = {**base, "links": [], "reason": "insufficient_alignment_support"}
        self.assertEqual(s.verify_screen(base, guard)["unknown"], 1)
        with self.assertRaises(ValueError):
            s.verify_screen(base, {**guard, "links": [[1, 0]]})
        with self.assertRaises(ValueError):
            s.verify_screen(base, {**guard, "reason": "ambiguous_alignment"})

    def test_plan(self):
        pin = t.b.read(t.PLAN)
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["sources"]["design"], digest(t.DESIGN))
        self.assertEqual(
            [sum(row[i] for row in pin["layout"]) for i in (2, 3)], [195, 49]
        )
        for name, value in pin["helpers"].items():
            self.assertEqual(value, digest(HERE / (name + ".py")))
        for arm, req in pin["arms"].items():
            self.assertEqual(req, t.config(arm))
            self.assertEqual(req["policy"]["max_steps"], 64)
