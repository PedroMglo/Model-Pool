"""Public checks for the overlap replay, crossover and diagnostic refusals."""

import unittest
from collections import Counter
from unittest.mock import patch

import additional_records as ledger
import overlap_restart as recovery
import overlap_trial as trial
from check import HERE, LOCK, digest

from model_pool_mcp.qualification import seal

ROOT = HERE / "results"
RESULT = ROOT / "overlap.json"
AUDIT = ROOT / "overlap-audit.json"


class Development(unittest.TestCase):
    def test_receipts(self):
        path = ROOT / "abstention-dev.json"
        data = ledger.read(path)
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "abstention_study.py"))
        self.assertEqual(data["capture"], digest(HERE / "abstention_dev.py"))
        self.assertEqual(len(data["receipts"]), 7)
        for k, v in data["sources"].items():
            self.assertEqual(digest(ROOT / k), v)
        package = ledger.read(ROOT / "delivery-adaptive.json")["package"]
        self.assertEqual(
            data["engine"],
            seal({k: v for k, v in package.items() if k.endswith(".py")}),
        )
        replay = ledger.read(ROOT / "guard-replay.json")
        self.assertEqual(replay["protocol"], LOCK)
        self.assertEqual(replay["source"], digest(path))
        self.assertEqual(replay["adapter"], digest(HERE / "guard_replay.py"))
        self.assertEqual(replay["policy"], trial.GUARD)
        for title, views in data["studies"].items():
            for kind, apps in views.items():
                self.assertEqual(len(apps), 3)
                if kind == "disjoint":
                    continue
                actual = replay["original"][f"{title}/{kind}"]
                for key in ("correct", "wrong", "deferred", "loss"):
                    for arm, variant in (("adaptive", "adaptive"), ("guarded", "weak")):
                        self.assertEqual(
                            actual[f"{arm}_{key}"],
                            sum(a[variant][key] for a in apps.values()),
                        )

    def test_coverage_tradeoff(self):
        replay = ledger.read(ROOT / "guard-replay.json")
        self.assertEqual(
            [r["available"] for r in replay["mixes"].values()], [0, 268, 548, 820, 1106]
        )
        for r in replay["mixes"].values():
            self.assertEqual((r["sources"], r["blocks"]), (1113, 26))
            for method in ("adaptive", "guarded"):
                self.assertEqual(
                    r[method + "_loss"],
                    10 * r[method + "_wrong"] + r[method + "_deferred"],
                )
        disjoint, sparse = (replay["mixes"][i] for i in ("0", "25"))
        self.assertEqual(
            (
                disjoint["refused"],
                disjoint["adaptive_wrong"],
                disjoint["guarded_wrong"],
            ),
            (26, 255, 0),
        )
        self.assertEqual(
            (sparse["refused"], sparse["guarded_wrong"], sparse["guarded_correct"]),
            (16, 48, 98),
        )
        old = replay["original"]["cascade/complete"]
        self.assertGreater(old["guarded_loss"], old["adaptive_loss"])

    def test_restart(self):
        plan = ledger.read(recovery.PLAN)
        original = ledger.read(recovery.ORIGINAL)
        restart = plan.pop("restart")
        self.assertEqual(restart["original"], digest(recovery.ORIGINAL))
        self.assertEqual(
            sum(r["completed_files"] for r in restart["interrupted"].values()), 38
        )
        self.assertEqual(
            plan["helpers"].pop("overlap_restart.py"),
            digest(HERE / "overlap_restart.py"),
        )
        self.assertNotEqual(plan.pop("hardware"), original.pop("hardware"))
        self.assertEqual(plan, original)

    def test_partition(self):
        for spec in ledger.read(trial.PLAN)["sources"].values():
            n = spec["counts"]["eligible"]
            parts = list(trial.groups(list(range(n))))
            self.assertEqual([t for t, *_ in parts], ["partial", "disjoint"])
            for tag, _, left, right in parts:
                view = spec["views"][tag]
                self.assertEqual(
                    (len(set(left)), len(set(right)), len(set(left) & set(right))),
                    (view["sources"], view["candidates"], view["available"]),
                )
                self.assertEqual(set(left) | set(right), set(range(n)))

    def test_disjoint_has_no_estimated_recall(self):
        records = {
            k: {
                "links": [],
                "seconds": 1,
                "elapsed": 1,
                "parity": [True] * 3,
                "abstention": "ambiguous_alignment",
            }
            for k in trial.ARMS
        }
        records["adaptive"]["links"] = [[0, 1]]
        records["adaptive"]["abstention"] = None
        records["guarded"]["abstention"] = "insufficient_alignment_support"
        data = trial.summarize([0, 1], [2, 3], records)
        self.assertEqual(data["effect"]["loss_change"], -10)
        before, after = (data["methods"][k] for k in ("adaptive", "guarded"))
        self.assertIsNone(before["recall"])
        self.assertEqual(before["precision"], 0)
        self.assertIsNone(after["precision"])
        self.assertIsNone(after["f1"])
        self.assertEqual(after["failed_rows"], 0)


class HeldOut(unittest.TestCase):
    def test_population(self):
        data = ledger.read(RESULT)
        keys = set()
        for disjoint, tag, n, available in (
            (False, "partial", 185, 150),
            (True, "disjoint", 109, 0),
        ):
            rows = list(ledger.overlap(disjoint=disjoint))
            self.assertEqual(len(rows), 27)
            self.assertEqual(sum(r.cases for r in rows), 9 * n)
            self.assertEqual(sum(r.decisions is not None for r in rows), 24)
            self.assertEqual(sum(r["defer_all"] for r in data[tag].values()), available)
            self.assertFalse(keys & {r.key for r in rows})
            keys.update(r.key for r in rows)
            for r in rows:
                self.assertEqual(
                    r.scope.split, "diagnostic" if disjoint else "evaluation"
                )
                self.assertEqual(r.scope.eligible, r.cases)
                if r.decisions:
                    self.assertEqual(r.decisions.failures, 0)
                    self.assertEqual(r.decisions.traced, r.cases)
                    self.assertEqual(r.decisions.leaks, 0)
                    self.assertIsNotNone(r.resources)
        self.assertEqual(len(keys), 54)

    def test_control_integrity(self):
        for key, value in (
            ("controls", 1),
            ("targets", 0),
            ("loss", None),
            ("support", {}),
            ("accepted", -1),
        ):
            data = ledger.read(RESULT)
            first = next(iter(data["partial"].values()))
            first["methods"]["guarded"][key] = value
            with (
                patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
                self.assertRaises(ValueError),
            ):
                list(ledger.overlap())

    def test_audit(self):
        data, audit = ledger.read(RESULT), ledger.read(AUDIT)
        self.assertEqual(audit["adapter"], digest(HERE / "overlap_audit.py"))
        self.assertEqual(audit["protocol"], LOCK)
        self.assertEqual(audit["source"], digest(RESULT))
        for k, v in audit["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        for tag in ("partial", "disjoint"):
            for name, group in data[tag].items():
                entry = audit["applications"][tag][name]
                self.assertEqual(
                    entry["strict"], group["methods"]["consensus"]["accepted"]
                )
                self.assertEqual(
                    entry["change"]["net_cost"], group["effect"]["loss_change"]
                )
                for arm, metrics in group["methods"].items():
                    c = Counter(entry["methods"][arm])
                    self.assertEqual(metrics["loss"], c["loss"])
                    self.assertEqual(metrics["correct"], c["correct"])
                    self.assertEqual(metrics["false_links"], c["wrong"] + c["spurious"])
                    self.assertEqual(metrics["false_on_missing"], c["spurious"])

    def test_marginal_accounting(self):
        audit = ledger.read(AUDIT)
        for tag, group in audit["aggregate"].items():
            challenger = Counter(group["methods"]["guarded"])
            for arm, delta in group["guarded_vs"].items():
                control = Counter(group["methods"][arm])
                self.assertEqual(
                    challenger["correct"] - control["correct"],
                    delta["gained"] - delta["lost"],
                )
                self.assertEqual(
                    challenger["wrong"] + challenger["spurious"],
                    delta["introduced"] + delta["shared_wrong_links"],
                )
                self.assertEqual(
                    control["wrong"] + control["spurious"],
                    delta["avoided"] + delta["shared_wrong_links"],
                )
                self.assertGreaterEqual(
                    delta["shared_wrong_sources"], delta["shared_wrong_links"]
                )
                for key, value in delta.items():
                    self.assertEqual(
                        value,
                        sum(
                            app["guarded_vs"][arm][key]
                            for app in audit["applications"][tag].values()
                        ),
                    )
            self.assertEqual(group["guarded_vs"]["adaptive"]["introduced"], 0)
            self.assertEqual(group["guarded_vs"]["adaptive"]["gained"], 0)
            self.assertEqual(group["change"]["changed_target"], 0)


class MatrixChecks(unittest.TestCase):
    def test_incomplete_or_different_suite_is_rejected(self):
        import delivery
        import overlap_delivery as receipt

        with receipt.installation():
            wheel = ledger.read(delivery.INSTALL)["installation"]["candidate"]["wheel"]
            reports = {delivery.INSTALL: ledger.read(delivery.INSTALL)}
            for i, f in zip((11, 12, 13), delivery.CI, strict=True):
                ci = ledger.read(ROOT / f"ci3{i}-distractors.json")
                # These are generated fixtures for the current workflow; the
                # historical receipts retain their original workflow fingerprint.
                ci["workflow"] = digest(HERE.parent / ".github/workflows/ci.yml")
                ci["wheel"] = wheel
                ci["suites"]["tests"].update(passed=235, ran=242)
                ci["suites"]["benchmarks"]["tests"] = seal(
                    {f.name: digest(f) for f in HERE.glob("test_*.py")}
                )
                reports[f] = ci
            with patch.object(delivery, "read", side_effect=reports.__getitem__):
                receipt.check_matrix()
                with (
                    patch.dict(reports[delivery.CI[-1]], {"workflow": "f" * 64}),
                    self.assertRaisesRegex(ValueError, "Matrix drift"),
                ):
                    receipt.check_matrix()
                suite = reports[delivery.CI[-1]]["suites"]["benchmarks"]
                for key, value in (
                    ("skipped", ["unexpected"]),
                    ("tests", "f" * 64),
                    ("ran", 0),
                ):
                    with (
                        patch.dict(suite, {key: value}),
                        self.assertRaisesRegex(ValueError, "Matrix drift"),
                    ):
                        receipt.check_matrix()
                with (
                    patch.dict(suite, {"passed": 1, "ran": 1}),
                    self.assertRaisesRegex(ValueError, "Inconsistent benchmark counts"),
                ):
                    receipt.check_matrix()
