"""Cross-check the pinned CLI transfer audit using public aggregates only."""

import unittest
from collections import Counter

import transfer_gate as audit
from check import HERE, LOCK, digest
from squad_context import read


class TransferGate(unittest.TestCase):
    def setUp(self):
        self.plan = read(audit.PLAN)
        self.receipt = read(audit.RESULT)

    def test_pins_and_population(self):
        self.assertEqual(self.plan["protocol"], LOCK)
        self.assertEqual(self.receipt["plan"], digest(audit.PLAN))
        self.assertFalse(self.receipt["promotion"])
        self.assertEqual(
            self.plan["wheel"],
            read(HERE / "results/offline-transfergate.json")["installation"][
                "candidate"
            ]["wheel"],
        )
        for k, value in self.plan["helpers"].items():
            self.assertEqual(digest(HERE / k), value)
        panels = self.plan["panels"]
        self.assertEqual(len(panels), 11)
        self.assertEqual(
            {row["registration"] for row in panels.values()},
            {digest(HERE / f"{study}-plan.json") for study in audit.STUDIES},
        )
        self.assertEqual(sum(row["count"] for row in panels.values()), 528)
        self.assertEqual(set(self.receipt["profiles"]), set(self.plan["profiles"]))

    def test_recommendations_and_costs(self):
        for report in self.receipt["profiles"].values():
            panels = report["panels"]
            self.assertEqual(set(panels), set(self.plan["panels"]))
            self.assertEqual(len({k for p in panels.values() for k in p["folds"]}), 30)
            results = Counter()
            decisions = Counter()
            for panel in panels.values():
                folds = panel["folds"]
                self.assertEqual(len(folds), 3)
                for f in folds.values():
                    results[f["outcome"]] += 1
                    if f["outcome"] == "pass":
                        self.assertTrue(f["choice"])
                        self.assertFalse(f["issues"])
                        self.assertGreaterEqual(f["excess_ms"], 0)
                        self.assertEqual(f["excess_ms"], f["held_ms"] - f["fastest_ms"])
                    else:
                        self.assertIsNone(f["excess_ms"])
                        if f["choice"]:
                            self.assertTrue(f["issues"])
                            self.assertEqual(f["outcome"], "fail")
                        else:
                            self.assertEqual(
                                f["outcome"],
                                "missed" if f["fastest_eligible"] else "defer",
                            )
                keep = all(
                    f["outcome"] == "pass" and f["choice"] == panel["stress"]
                    for f in folds.values()
                )
                self.assertEqual(panel["choice"], panel["stress"] if keep else None)
                self.assertEqual(panel["reason"] is None, keep)
                decisions[panel["reason"] or "retained"] += 1
            self.assertEqual(report["reasons"], dict(decisions))
            self.assertEqual(report["outcomes"], dict(results))

    def test_earlier_predictions_and_failures(self):
        count = 0
        for profile, history in read(audit.HISTORY)["cases"].items():
            panels = self.receipt["profiles"][profile]["panels"]
            for row in history:
                study = row["study"]
                panel = panels["overlap-restart" if study == "overlap" else study]
                actual = panel["folds"][row["origin"]]
                self.assertEqual(actual["choice"], row["stress"])
                if row["stress"]:
                    self.assertEqual(actual["issues"], row["issues"][row["stress"]])
                count += 1
        self.assertEqual(count, 72)
        self.assertEqual(count, self.receipt["verified"])
        for study, origin in (
            ("assignment", "konsole"),
            ("audited-pairs", "rhythmbox"),
        ):
            panel = self.receipt["profiles"]["base"]["panels"][study]
            self.assertEqual(panel["reason"], "transfer_failure")
            self.assertIn("stress.precision", panel["folds"][origin]["issues"])
