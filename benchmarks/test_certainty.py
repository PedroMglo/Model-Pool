"""Public checks on independent margin evaluation, cost, scope and parity."""

import unittest
from collections import Counter
from unittest.mock import patch

import additional_records as ledger
from check import HERE, LOCK, digest

from model_pool_mcp.alignment_policy import selection

ROOT = HERE / "results"
RESULT = ROOT / "certainty.json"


class Margin(unittest.TestCase):
    def test_development(self):
        data = ledger.read(ROOT / "certainty-dev.json")
        guard = selection(10, "margin")["guard"]
        self.assertEqual(guard["calibration"], digest(ROOT / "certainty-dev.json"))
        self.assertEqual(data["adapter"], digest(HERE / "certainty_dev.py"))
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["policy"], selection(10, "overlap"))
        self.assertEqual(
            data["receipts"], ledger.read(ROOT / "abstention-dev.json")["receipts"]
        )
        winner = min(data["grid"], key=lambda r: (r["failures"], r["loss"], r["wrong"]))
        self.assertEqual(data["chosen"], winner)
        self.assertEqual(winner["feature"], "primary_margin_or_secondary_local")
        self.assertEqual(
            winner["floor"],
            [guard["minimum_primary_margin"], guard["minimum_secondary_contrast"]],
        )
        totals = Counter()
        for row in data["groups"].values():
            totals.update(row)
            if row["available"]:
                self.assertGreater(row["accepted"], 0)
                self.assertLessEqual(50 * row["wrong"], row["accepted"])
            else:
                self.assertEqual(row["accepted"], 0)
        for k, v in totals.items():
            self.assertEqual(v, winner[k])
        self.assertGreater(winner["loss"], data["grid"][0]["loss"])

    def test_evidence(self):
        keys = set()
        for disjoint, n in ((False, 286), (True, 169)):
            rows = list(ledger.overlap(margin=True, disjoint=disjoint))
            self.assertEqual(len(rows), 30)
            self.assertEqual(sum(r.cases for r in rows), 10 * n)
            self.assertEqual(sum(r.decisions is not None for r in rows), 27)
            for r in rows:
                keys.add(r.key)
                if r.decisions:
                    self.assertEqual(r.decisions.failures, 0)
                    self.assertEqual(r.decisions.traced, r.cases)
                    self.assertEqual(r.decisions.leaks, 0)
                    self.assertIsNotNone(r.resources)
        self.assertEqual(len(keys), 60)

    def test_margin_effect_tampering(self):
        data = ledger.read(RESULT)
        next(iter(data["partial"].values()))["margin_effect"]["lost_correct"] += 1
        with (
            patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
            self.assertRaisesRegex(ValueError, "Margin effect"),
        ):
            list(ledger.overlap(margin=True))

    def test_audit(self):
        data = ledger.read(RESULT)
        audit = ledger.read(ROOT / "certainty-audit.json")
        self.assertEqual(audit["adapter"], digest(HERE / "certainty_audit.py"))
        self.assertEqual(audit["protocol"], LOCK)
        self.assertEqual(audit["source"], digest(RESULT))
        for k, v in audit["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        for tag in ("partial", "disjoint"):
            for name, group in data[tag].items():
                entry = audit["applications"][tag][name]
                self.assertEqual(
                    entry["margin_change"]["net_cost"],
                    group["margin_effect"]["loss_change"],
                )
                for arm, metrics in group["methods"].items():
                    c = Counter(entry["methods"][arm])
                    self.assertEqual(metrics["loss"], c["loss"])
                    self.assertEqual(metrics["correct"], c["correct"])
                    self.assertEqual(metrics["false_links"], c["wrong"] + c["spurious"])
            for arm, c in audit["aggregate"][tag]["methods"].items():
                total = Counter()
                for app in audit["applications"][tag].values():
                    total.update(app["methods"][arm])
                self.assertEqual(Counter(c), total)

    def test_alignment_budget(self):
        plan = ledger.read(RESULT)["receipt"]
        rows = [
            ledger.read(ROOT / f"step-preview-{stage}.json")
            for stage in ("before", "after")
        ]
        for row in rows:
            self.assertEqual(row["protocol"], LOCK)
            self.assertEqual(row["adapter"], digest(HERE / "step_preview.py"))
            self.assertEqual(row["source"], digest(RESULT))
            self.assertEqual(row["totals"]["requests"], 54)
            self.assertEqual(row["totals"]["actual"], 1110)
        self.assertEqual(rows[0]["engine"], plan["engines"]["adaptive"])
        self.assertNotEqual(rows[1]["engine"], rows[0]["engine"])
        self.assertEqual(rows[0]["totals"]["matched"], 0)
        after = rows[1]["totals"]
        self.assertEqual(after["matched"], 54)
        self.assertEqual(after["shortfall_detected"], 54)
        self.assertEqual(after["observed_denial"] + after["optional_review"], 54)
        self.assertEqual(after["mandatory"] + after["conditional"], after["actual"])
