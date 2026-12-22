"""Audit what an additional field verifier changes without rerunning the models."""

import unittest

import field_rescue as s
from check import HERE, LOCK, digest


class Rescue(unittest.TestCase):
    def test_only_unmatched_proposals(self):
        a, b, c = (0, 0), (1, 1), (2, 2)
        self.assertEqual(s.rescue({a, b, c}, {a}, {b, (2, 0), (0, 2)}), ({a, b}, True))
        self.assertEqual(s.rescue({a}, {a}, {(1, 1)}), ({a}, False))
        for duplicate in ((0, 1), (1, 0)):
            with self.assertRaises(ValueError):
                s.rescue({a, duplicate}, set(), set())

    def test_cost_and_margins(self):
        d = s.b.read(HERE / "results/field-rescue.json")
        self.assertEqual(d["protocol"], LOCK)
        self.assertEqual(d["scorer"], digest(HERE / "field_rescue.py"))
        self.assertEqual(d["design"], digest(s.DESIGN))
        self.assertEqual(d["reference"], digest(s.REFERENCE))
        reference = s.b.read(s.REFERENCE)
        self.assertEqual(
            d["gates"],
            {"loss": True, "precision": False, "intervals": False, "disjoint": False},
        )
        self.assertEqual(s.gates(d["results"]), d["gates"])
        for view, rows in d["blocks"].items():
            self.assertEqual(len(rows), 8)
            self.assertEqual(s.summarize(rows), d["results"][view])
            for i, row in enumerate(rows):
                for model in (s.t.BASE, s.t.PEER):
                    baseline = row["methods"][model + "/single"]
                    self.assertEqual(
                        baseline,
                        reference["blocks"][view][i]["methods"][model + "/" + model],
                    )
                    fallback = row["methods"][model + "/rescue"]
                    self.assertLessEqual(fallback["steps"], 64)
                    self.assertEqual(fallback["steps"], 63)
                    self.assertGreaterEqual(fallback["correct"], baseline["correct"])
                    self.assertGreaterEqual(fallback["wrong"], baseline["wrong"])
            change = d["results"][view]["changes"][s.t.BASE + "/single"]
            self.assertEqual(change["prevented"] + change["lost"], 0)
            self.assertEqual(
                (change["recovered"], change["introduced"]),
                (39, 3) if view == "partial" else (0, 5),
            )
