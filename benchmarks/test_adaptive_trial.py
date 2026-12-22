"""Audit public aggregates without accessing local catalogues or weights."""

import unittest
from collections import Counter
from unittest.mock import patch

import additional_records as ledger
import alignment_calibration as calibration
from check import HERE, LOCK, digest

from model_pool_mcp.alignment_policy import selection

PROFILE = HERE.parent / "src/model_pool_mcp/alignment_profile.json"
PLAN = HERE / "adaptive-plan.json"
SOURCE = HERE / "results/adaptive.json"
AUDIT = HERE / "results/adaptive-audit.json"


class Calibration(unittest.TestCase):
    def test_profile(self):
        data = ledger.read(PROFILE)
        policy = selection(10)
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "alignment_calibration.py"))
        self.assertEqual(policy["profile"], digest(PROFILE))
        self.assertEqual(data["max_error_cost"], calibration.profile(data["counts"]))
        self.assertEqual(policy["excluded"], {"center_only": "precision"})
        prior = set()
        totals = Counter()
        for filename, sha in data["inputs"].items():
            file = HERE / "results" / filename
            self.assertEqual(sha, digest(file))
            pin = ledger.read(file)["receipt"]
            self.assertEqual(pin["models"], dict(policy["encoders"]))
            prior.update(pin["sources"])
        self.assertEqual(len(prior), 6)
        self.assertEqual(prior, data["counts"].keys())
        for app in data["counts"].values():
            for tier, counts in app.items():
                totals[tier] += sum(counts.values())
                totals[tier + "_wrong"] += counts["wrong"]
        self.assertEqual(
            [(totals[k], totals[k + "_wrong"]) for k in calibration.TIERS],
            [(1120, 0), (223, 1), (705, 4), (69, 0), (75, 31)],
        )
        plan = ledger.read(PLAN)
        self.assertEqual(plan["selection"], policy)
        self.assertFalse(prior & set(plan["sources"]))
        self.assertEqual(
            [x["counts"]["eligible"] for x in plan["sources"].values()], [119, 56, 55]
        )

    def test_endpoint_and_precision(self):
        self.assertEqual(calibration.limit(97, 3), 0)
        self.assertEqual(calibration.limit(98, 2), 32)
        self.assertEqual(calibration.limit(0, 0), 0)
        anchor = {(0, 0)}
        candidates = {(1, 2), (2, 1), (3, 3)}
        out = calibration.strata(
            anchor, anchor | candidates, anchor, anchor | candidates, anchor | {(1, 1)}
        )
        self.assertEqual(out["corroborated"], {(3, 3)})
        with self.assertRaises(ValueError):
            calibration.strata({(0, 1)}, anchor, anchor, anchor, anchor)


class AdaptiveStudy(unittest.TestCase):
    def test_reconciled(self):
        report = ledger.read(SOURCE)
        audit = ledger.read(AUDIT)
        self.assertEqual(report["receipt"], ledger.read(PLAN))
        self.assertEqual(audit["protocol"], LOCK)
        self.assertEqual(audit["source"], digest(SOURCE))
        self.assertEqual(audit["adapter"], digest(HERE / "adaptive_audit.py"))
        for k, v in audit["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        for tag, key in (("complete", "results"), ("missing", "stress")):
            track = audit["results"][tag]
            self.assertEqual(track["applications"].keys(), report[key].keys())
            group = track["pooled"]
            self.assertEqual(group["cases"], 230)
            self.assertEqual(group["counts"]["adaptive"], group["projections"]["10"])
            for p, counts in group["projections"].items():
                eligible = selection(int(p))["eligible"]
                stats = Counter(counts)
                self.assertEqual(sum(stats.values()), 230)
                self.assertEqual(
                    stats["correct"],
                    sum(group["strata"].get(t + "_correct", 0) for t in eligible),
                )
                self.assertEqual(
                    stats["correct"] + stats["wrong"] + stats["spurious"],
                    sum(group["strata"].get(t, 0) for t in eligible),
                )
            for arm, c in group["counts"].items():
                apps = track["applications"].values()
                self.assertEqual(
                    c, sum((Counter(a["counts"][arm]) for a in apps), Counter())
                )
                self.assertEqual(sum(c.values()), 230)
                for price, loss in group["prices"].items():
                    self.assertEqual(
                        loss[arm],
                        c.get("deferred", 0)
                        + int(price) * (c.get("wrong", 0) + c.get("spurious", 0)),
                    )
                if arm == "defer_all":
                    continue
                rows = [r["methods"][arm] for r in report[key].values()]
                self.assertEqual(sum(r["correct"] for r in rows), c.get("correct", 0))
                self.assertEqual(
                    sum(r["targets"] for r in rows), 230 if tag == "complete" else 183
                )
                if arm != "lexical":
                    self.assertTrue(
                        all(
                            r["parity"] == [True] * 3 and r["denied"] == 1 for r in rows
                        )
                    )

    def test_ledger(self):
        for stress in (False, True):
            rows = list(
                ledger.localization(
                    assignment=True, priced=True, adaptive=True, stress=stress
                )
            )
            self.assertEqual(len(rows), 24)
            self.assertEqual(sum(r.scope.channel == "analyze" for r in rows), 21)
            self.assertEqual(
                {r.scope.split for r in rows},
                {"diagnostic" if stress else "evaluation"},
            )
            self.assertEqual({r.preregistration for r in rows}, {digest(PLAN)})
            self.assertEqual(
                sum(r.cases for r in rows if r.configuration == "adaptive"), 230
            )

    def test_missing_control_or_invalid_tier(self):
        original = ledger.read
        for key in ("controls", "tiers"):
            changed = original(SOURCE)
            changed["results"]["grep"][key] = (
                0 if key == "controls" else {"center_only": 1}
            )
            with (
                patch.object(
                    ledger,
                    "read",
                    side_effect=lambda path, changed=changed: (
                        changed if path == SOURCE else original(path)
                    ),
                ),
                self.assertRaisesRegex(ValueError, "Adaptive controls"),
            ):
                list(ledger.localization(assignment=True, priced=True, adaptive=True))
