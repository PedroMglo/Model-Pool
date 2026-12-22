"""Reconcile diagnostics without model weights, a network connection or raw data."""

import json
import unittest

from check import HERE, LOCK, digest


class Development(unittest.TestCase):
    def test_bilingual(self):
        report = json.loads((HERE / "results/retrieval-diagnostic.json").read_text())
        self.assertEqual(report["adapter"], digest(HERE / "retrieval_diagnostic.py"))
        self.assertEqual(report["lock"], LOCK)
        rows = report["cases"]
        self.assertEqual(len(rows), 8)
        self.assertEqual(
            {row["language"] for row in rows if row["adaptive"].get("ask_cli_parity")},
            {"pt", "en"},
        )
        for key, summary in report["summary"].items():
            self.assertEqual(sum(r[key]["correct"] for r in rows), summary["correct"])
            self.assertEqual(
                sum(r[key]["models"] for r in rows), summary["model_loads"]
            )
            self.assertEqual(
                sum(r[key]["abstained"] for r in rows), summary["abstained"]
            )
            self.assertEqual(
                summary["correct"]
                + summary["adaptive_gains"]
                - summary["adaptive_losses"],
                report["summary"]["adaptive"]["correct"],
            )
            for row in rows:
                out = row[key]
                self.assertEqual(
                    out["correct"], out["first"] == row["gold"] and not out["tied"]
                )
                self.assertLessEqual(out["steps"], report["limits"]["max_steps"])
        self.assertTrue(
            all("e5-small" not in row["recovery"]["participants"] for row in rows)
        )

    def test_m4_inventory(self):
        files = json.loads((HERE / "m4-files.json").read_text())
        self.assertEqual(files["adapter"], digest(HERE / "m4_inventory.py"))
        self.assertEqual(files["lock"], LOCK)
        self.assertEqual(
            sum(record["count"] for record in files["archives"].values()), 99586
        )
        self.assertTrue(
            all(record["horizon"] <= 30 for record in files["archives"].values())
        )
        self.assertEqual(files["excluded"]["hourly"], {"count": 414, "horizon": 48})

    def test_m4_weekly(self):
        report = json.loads((HERE / "results/q04-weekly.json").read_text())
        pin = report["receipt"]
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "m4_weekly.py"))
        self.assertEqual(pin["inventory"], digest(HERE / "m4-files.json"))
        self.assertEqual(pin["transport"], digest(HERE / "check.py"))
        self.assertEqual(report["count"], 359)
        self.assertEqual(report["points"], 359 * 13)
        self.assertEqual(sum(report["methods"].values()), 359)
        self.assertEqual(report["parity"], 359)
        self.assertEqual(report["traces"], 359 * 4)
        self.assertEqual(report["models_loaded"] + report["generative_calls"], 0)
        self.assertLess(report["max_case_seconds"], pin["case_seconds"])
        naive = report["metrics"]["last"]
        for metrics in report["metrics"].values():
            self.assertEqual(
                sum(
                    metrics[k]
                    for k in ("adaptive_mae_wins", "adaptive_mae_losses", "ties")
                ),
                359,
            )
            self.assertAlmostEqual(
                metrics["owa"],
                0.5
                * (metrics["smape"] / naive["smape"] + metrics["mase"] / naive["mase"]),
            )

    def test_daily_transfer(self):
        report = json.loads((HERE / "results/q04-daily.json").read_text())
        receipt = report["receipt"]
        for key, name in (
            ("adapter", "m4_transfer.py"),
            ("helper", "m4_weekly.py"),
            ("prior", "results/q04-weekly.json"),
            ("inventory", "m4-files.json"),
        ):
            self.assertEqual(receipt[key], digest(HERE / name))
        self.assertEqual(receipt["lock"], LOCK)
        self.assertEqual(report["count"], 4227)
        self.assertEqual(report["points"], 4227 * 14)
        self.assertEqual(report["parity"], 43)
        self.assertEqual(report["traces"], 2 * (4227 + 43 * 3))
        self.assertEqual(report["generative_calls"] + report["models_loaded"], 0)
        self.assertLess(report["seconds"]["case"]["max"], receipt["case_seconds"])
        self.assertEqual(
            report["metrics"]["local"], report["metrics"]["without_linear_trend"]
        )
        naive = report["metrics"]["last"]
        for metrics in report["metrics"].values():
            self.assertEqual(
                sum(metrics[k] for k in ("local_mae_wins", "local_mae_losses", "ties")),
                4227,
            )
            self.assertAlmostEqual(
                metrics["owa"],
                0.5
                * (metrics["smape"] / naive["smape"] + metrics["mase"] / naive["mase"]),
            )

    def test_installation(self):
        for name in ("offline-wheels", "offline-wheels-batches"):
            self.audit_installation(name)

    def audit_installation(self, name):
        report = json.loads((HERE / f"results/{name}.json").read_text())
        self.assertEqual(report["candidate"], report["return"])
        self.assertNotEqual(report["candidate"]["engine"], report["baseline"]["engine"])
        for entry in report.values():
            self.assertEqual(entry["probe"], digest(HERE / "wheel_probe.py"))
            self.assertTrue(entry["legacy_cli"])
            self.assertEqual(entry["stdio"]["lock"], LOCK)
            self.assertEqual(len(entry["stdio"]["preview_only"]), 26)


class LocalClients(unittest.TestCase):
    def test_isolation(self):
        report = json.loads((HERE / "results/isolation.json").read_text())
        self.assertEqual(report["adapter"], digest(HERE / "isolation_probe.py"))
        self.assertEqual(len(set(report["engines"])), 2)
        self.assertEqual(report["marker_disclosures"], 0)
        self.assertEqual(report["revoked"], 2)
        self.assertEqual(report["policy_denials"], 2)
        self.assertTrue(report["cancel"]["slot_recovered"])
        self.assertGreaterEqual(report["cancel"]["worker_rss_kib"], 80 * 1024)
        for side in report["rounds"]:
            self.assertEqual(side["cross_denied"], side["rounds"])
            self.assertEqual(side["ok"] + side["busy"], side["rounds"])
            self.assertGreater(side["ok"], 0)

    def test_completeness(self):
        report = json.loads((HERE / "results/quotes.json").read_text())
        self.assertEqual(report["adapter"], digest(HERE / "quotes_probe.py"))
        self.assertEqual(
            report["consumer"], digest(HERE.parent / "examples/offline_quotes.py")
        )
        self.assertEqual(report["verified"], report["accepted"])
        self.assertEqual(report["accepted"], report["cases"]["normal"])
        self.assertEqual(report["pt_en_checks"], 2 * report["accepted"])
        self.assertEqual(
            report["accepted"] + report["refused"], sum(report["cases"].values())
        )
        self.assertEqual(report["refused"], 56)

    def test_full_installation(self):
        report = json.loads((HERE / "results/offline-full-first.json").read_text())
        self.assertEqual(report["baseline"], report["rollback"])
        self.assertNotEqual(report["baseline"]["engine"], report["candidate"]["engine"])
        self.assertEqual(report["tests"], 131)
        self.assertEqual(report["bundle"]["artifacts"], 130)
        self.assertEqual(
            report["bundle"]["adapter"], digest(HERE / "offline_bundle.py")
        )
        self.assertEqual(
            report["bundle"]["requirements"], digest(HERE / "local-cpu312.txt")
        )
        for key in ("baseline", "candidate", "rollback"):
            self.assertEqual(report[key]["probe"], digest(HERE / "wheel_probe.py"))
            self.assertEqual(report[key]["stdio"]["lock"], LOCK)
            self.assertTrue(report[key]["legacy_cli"])

    def test_repeat_full_installations(self):
        previous = json.loads((HERE / "results/offline-full-first.json").read_text())
        for name, count in (
            ("full", 131),
            ("pinned", 138),
            ("revocation", 143),
            ("dual", 145),
        ):
            with self.subTest(name=name):
                report = json.loads((HERE / f"results/offline-{name}.json").read_text())
                self.assertEqual(report["protocol"], LOCK)
                self.assertEqual(report["adapter"], digest(HERE / "offline_trial.py"))
                self.assertEqual(report["pins"], digest(HERE / "local-cpu312.txt"))
                self.assertEqual(report["baseline"], report["rollback"])
                self.assertEqual(report["baseline"], previous["baseline"])
                self.assertNotEqual(
                    report["candidate"]["engine"], previous["candidate"]["engine"]
                )
                self.assertTrue(report["offline"])
                self.assertEqual(report["dependencies"], 130)
                self.assertEqual(report["tests"], count)
                previous = report

    def test_isolation_in_flight(self):
        data = json.loads((HERE / "results/isolation-repeat.json").read_text())
        self.assertEqual(data["adapter"], digest(HERE / "isolation_repeat.py"))
        self.assertEqual(data["helper"], digest(HERE / "isolation_probe.py"))
        self.assertEqual(len(set(data["engines"])), 2)
        self.assertEqual(data["marker_disclosures"], 0)
        self.assertEqual(len(data["rounds"]), 6)
        for row in data["rounds"]:
            self.assertEqual(len(row["counts"]), 2)
            for client in row["counts"]:
                self.assertEqual(client["ok"] + client["busy"], 64)
                self.assertEqual(client["cross_denied"], 64)
                self.assertGreater(client["ok"], 0)
            for trial in ("embed", "vision", "revocation", "ocr_revocation"):
                event = row[trial]
                self.assertTrue(event["slot_recovered"])
                self.assertGreater(event["worker_rss_kib"], 0)
                self.assertGreater(event["until_exit_ms"], 0)
                if "revocation" in trial:
                    self.assertEqual(event["code"], "invalid_reference")
                else:
                    self.assertEqual(event.get("protocol_error", event.get("code")), 0)

    def test_symmetric_comparison(self):
        report = json.loads((HERE / "results/dual-diagnostic.json").read_text())
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(report["adapter"], digest(HERE / "dual_diagnostic.py"))
        for k, v in report["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        rows = report["cases"]
        self.assertEqual(len(rows), 8)
        self.assertEqual({r["language"] for r in rows if r.get("parity")}, {"pt", "en"})
        for r in rows:
            self.assertLessEqual(r["elapsed"], 600)
            self.assertEqual(r["dual"]["steps"], 3)
            self.assertEqual(r["dual"]["models"], 2)
            self.assertEqual(set(r["dual"]["participants"]), set(r["single_leaders"]))
            for name in ("default", "adaptive", "dual"):
                result = r[name]
                self.assertEqual(
                    result["correct"],
                    result["first"] == r["gold"] and not result["tied"],
                )
                self.assertLessEqual(result["steps"], report["policy"]["max_steps"])
        self.assertEqual(sum(r["default"]["correct"] for r in rows), 8)
        self.assertEqual(sum(r["dual"]["correct"] for r in rows), 4)
