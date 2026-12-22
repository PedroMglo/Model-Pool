"""Reconcile local Q05 and consumer evidence without Arrow, private inputs or weights."""

import json
import unittest
from statistics import fmean

from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class Gift(unittest.TestCase):
    def test_overlap_and_coverage(self):
        from gift_summary import summarize

        report = read("results/q05-summary.json")
        self.assertEqual(report, summarize())
        self.assertEqual(report["replication_origins"], 102520)
        self.assertEqual(
            sum(d["scaled_origins"] for d in report["domains"].values()), 8677
        )
        matches = read("results/q05-overlap.json")
        self.assertEqual(matches["adapter"], digest(HERE / "gift_overlap.py"))
        for path, sha in matches["inputs"].items():
            self.assertEqual(sha, digest(HERE / path))
        for g in matches["groups"].values():
            self.assertEqual(g["matched"], g["current"])
            self.assertEqual(g["prior"], g["matched"] + g["missing_from_current"])

    def test_inventory(self):
        manifest = read("gift-files.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "gift_inventory.py"))
        entries = manifest["entries"]
        self.assertEqual(len(entries), 97)
        eligible = {
            k for k, v in entries.items() if v["variates"] == 1 and v["horizon"] <= 30
        }
        self.assertEqual(eligible, {k for k, v in entries.items() if not v["excluded"]})
        self.assertEqual(len(eligible), 25)
        self.assertEqual(sum(entries[k]["size"] for k in eligible), 204110056)
        self.assertEqual(sum(bool(entries[k]["overlap"]) for k in eligible), 7)
        data = read("gift-partitions.json")
        self.assertEqual(data["inventory"], digest(HERE / "gift-files.json"))
        self.assertEqual(data["reader"], digest(HERE / "gift_partitions.py"))
        self.assertEqual(set(data["partitions"]), eligible)
        self.assertEqual(sum(r["origins"] for r in data["partitions"].values()), 206318)
        for r in data["partitions"].values():
            self.assertEqual(r["series"] * r["windows"], r["origins"])
            self.assertTrue(1 <= r["windows"] <= 20)
            self.assertEqual(r["short_histories"], 0)

    def test_single_series(self):
        result = read("results/q05-single.json")
        pin = result["receipt"]
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "gift_single.py"))
        self.assertEqual(pin["parts"], digest(HERE / "gift-partitions.json"))
        data = read("gift-partitions.json")["partitions"]
        groups = result["groups"]
        self.assertEqual(set(groups), {k for k, v in data.items() if v["series"] == 1})
        self.assertEqual(result["parity"], 83)
        self.assertEqual(result["traces"], 501)
        self.assertLess(result["case_max"], pin["case_seconds"])
        for key, r in groups.items():
            self.assertEqual(data[key]["origins"], r["origins"])
            self.assertEqual(
                r["zero_scale"] + r["missing_history"] + r["missing_target"], 0
            )
            for name, m in r["methods"].items():
                self.assertEqual(m["n"], r["origins"])
                self.assertEqual(
                    len(m["mae_by_lead"]),
                    read("gift-files.json")["entries"][key]["horizon"],
                )
                self.assertGreaterEqual(m["mase"], 0)
            self.assertEqual(
                r["methods"]["local"]["mase"],
                r["methods"]["without_linear_trend"]["mase"],
            )
        for domain, methods in result["macro"].items():
            for name, value in methods.items():
                self.assertAlmostEqual(
                    value,
                    fmean(
                        r["methods"][name]["mase"]
                        for r in groups.values()
                        if r["domain"] == domain
                    ),
                )

    def test_reader(self):
        record = read("results/reading-rehearsal.json")
        self.assertEqual(
            record["consumer"], digest(HERE.parent / "examples/offline_reading.py")
        )
        self.assertEqual(record["evaluator"], digest(HERE / "reading_review.py"))
        plan = record["plan"]
        self.assertEqual(record["combinations"], 2 ** len(record["documents"]))
        self.assertEqual(plan["words"], record["optimal_words"])
        self.assertLessEqual(plan["bytes"], record["quota"])
        self.assertTrue(plan["verification"]["verified"])
        self.assertEqual(record["revoked"], "invalid_reference")
        self.assertNotIn("local:", json.dumps(record))


class GiftGroups(unittest.TestCase):
    def audit(self, name):
        result = read(f"results/q05-{name}.json")
        pin = result["receipt"]
        manifest = read("gift-files.json")["entries"]
        parts = read("gift-partitions.json")["partitions"]
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / f"gift_{name}.py"))
        self.assertEqual(pin["parts"], digest(HERE / "gift-partitions.json"))
        for path, sha in pin["helpers"].items():
            self.assertEqual(sha, digest(HERE / path))
        group = result["groups"]
        self.assertEqual(set(pin["scope"]), set(group))
        self.assertEqual(result["models_loaded"] + result["generative_calls"], 0)
        self.assertLess(result["case_max"], pin["case_seconds"])
        self.assertLessEqual(result["p50"], result["p95"])
        self.assertEqual(
            sum(r["origins"] - r["missing_history"] for r in group.values()),
            result["predicted"],
        )
        for key, row in group.items():
            spec = manifest[key]
            self.assertFalse(spec["overlap"] or spec["excluded"])
            self.assertEqual(row["origins"], parts[key]["origins"])
            n = row["origins"] - row["missing_history"] - row["missing_target"]
            if not n:
                self.assertFalse(row["methods"])
                continue
            for method in ("rolling", "local", "persistence"):
                stats = row["methods"][method]
                self.assertEqual(stats["n"], n)
                self.assertEqual(stats["scaled_cases"], n - row["zero_scale"])
                self.assertEqual(len(stats["mae_by_lead"]), spec["horizon"])
            self.assertEqual(
                row["methods"]["local"]["mase"],
                row["methods"]["without_linear_trend"]["mase"],
            )
        for domain, methods in result["macro"].items():
            for method, value in methods.items():
                self.assertAlmostEqual(
                    value,
                    fmean(
                        r["methods"][method]["mase"]
                        for r in group.values()
                        if r["domain"] == domain and r["methods"]
                    ),
                )
        return result

    def test_grouped(self):
        result = self.audit("grouped")
        self.assertEqual(len(result["groups"]), 11)
        self.assertEqual(result["predicted"], 5193)
        self.assertEqual(result["traces"], 2 * 5193 + 2 * 767 + 3 * 54)

    def test_weather(self):
        result = self.audit("weather")
        self.assertEqual(result["predicted"], 3518)
        self.assertEqual(result["traces"], 2 * 3518 + 3 * 42)

    def test_gap_diagnostic(self):
        result = read("results/gap-diagnostic.json")
        pin = result["receipt"]
        self.assertEqual(pin["adapter"], digest(HERE / "gap_diagnostic.py"))
        for path, sha in pin["helpers"].items():
            self.assertEqual(sha, digest(HERE / path))
        n = sum(g["n"] for g in result["groups"].values())
        self.assertEqual(n, 256)
        self.assertEqual(result["refusals"], 2 * n)
        self.assertEqual(result["traces"], 3 * n + 3 * result["parity"])
        self.assertLess(result["case_max"], pin["case_seconds"])

    def test_histories_with_gaps(self):
        path = HERE / "results/q05-gaps.json"
        data = json.loads(path.read_text())
        groups = data["groups"]
        pin = data["receipt"]
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "gift_gaps.py"))
        self.assertLess(data["case_max"], pin["case_seconds"])
        self.assertEqual({k: g["origins"] for k, g in groups.items()}, pin["scope"])
        self.assertEqual(sum(pin["scope"].values()), 95004)
        self.assertEqual(
            data["traces"],
            95004 - sum(g["refused"] for g in groups.values()) + 3 * data["parity"],
        )
        for r in groups.values():
            n = r["origins"] - r["refused"] - r["missing_target"]
            self.assertGreaterEqual(n, r["zero_scale"])
            if n:
                self.assertEqual(
                    set(r["methods"]), {"rolling", "persistence", "seasonal"}
                )
                self.assertTrue(0 <= r["coverage"] <= 1)
                for m in r["methods"].values():
                    self.assertTrue(all(x >= 0 for x in m["mae_by_lead"]))
                    self.assertEqual(m["mase"] is None, n == r["zero_scale"])

    def test_replication_accounting(self):
        report = read("results/q05-replication.json")
        groups = report["groups"]
        pin = report["receipt"]
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "gift_replication.py"))
        self.assertEqual(
            sorted(groups), sorted(read("results/q05-overlap.json")["groups"])
        )
        interruptions = 0
        for key in ("recovery", "restart"):
            checkpoint = pin[key]
            self.assertEqual(
                checkpoint["skip_per_worker"],
                checkpoint["calls"] - checkpoint["accounted"] + 1,
            )
            interruptions += pin["workers"] * checkpoint["skip_per_worker"]
        self.assertEqual(interruptions, 78)
        self.assertEqual(sum(r["interrupted"] for r in groups.values()), interruptions)
        self.assertEqual(sum(r["missing_history"] for r in groups.values()), 1696)
        self.assertEqual(sum(r["origins"] for r in groups.values()), 102520)
        self.assertEqual(
            sum(r["methods"]["rolling"]["scaled_cases"] for r in groups.values()),
            report["predicted"],
        )
        self.assertEqual(report["predicted"], 100746)
        self.assertEqual(report["traces"], report["predicted"] + 3 * report["parity"])
        self.assertEqual(report["models_loaded"] + report["generative_calls"], 0)
        for group in groups.values():
            expected = (
                group["origins"] - group["interrupted"] - group["missing_history"]
            )
            for method in group["methods"].values():
                self.assertEqual(method["scaled_cases"], expected)

    def test_band_audit(self):
        data = read("results/q05-bands.json")
        self.assertEqual(data["adapter"], digest(HERE / "gift_bands.py"))
        self.assertEqual(data["parts"], digest(HERE / "gift-partitions.json"))
        self.assertEqual(data["protocol"], LOCK)
        all_groups = data["groups"]
        missing = {}
        paired = []
        for batch, groups in all_groups.items():
            filename = f"q05-{batch}.json"
            self.assertEqual(
                data["sources"][filename], digest(HERE / "results" / filename)
            )
            originals = read("results/" + filename)["groups"]
            self.assertEqual(groups.keys(), originals.keys())
            for key, row in groups.items():
                reference = originals[key]
                self.assertEqual(row["origins"], reference["origins"])
                self.assertEqual(
                    row["scored"] + row["missing_target"] + row["excluded"],
                    row["origins"],
                )
                self.assertEqual(row["zero_scale"], reference["zero_scale"])
                if batch != "gaps" and row["excluded"]:
                    missing[key] = row["excluded"]
                for method, leads in row["methods"].items():
                    total = 0
                    for i, lead in enumerate(leads, 1):
                        self.assertEqual(lead["lead"], i)
                        self.assertEqual(
                            sum(lead.get(k, 0) for k in ("below", "above", "covered")),
                            lead["n"],
                        )
                        self.assertGreaterEqual(lead["width"], 0)
                        total += lead.get("covered", 0)
                    expected = (
                        reference["coverage"]
                        if batch == "gaps"
                        else reference["methods"][method]["coverage"]
                    )
                    self.assertAlmostEqual(total / sum(r["n"] for r in leads), expected)
                if row["paired"]:
                    counts = row["paired"]
                    paired.append(row)
                    for method in ["local", "rolling"]:
                        self.assertEqual(
                            sum(
                                lead.get("covered", 0)
                                for lead in row["methods"][method]
                            ),
                            counts.get("both", 0) + counts.get(method + "_only", 0),
                        )
                    self.assertEqual(
                        sum(counts.values()),
                        row["scored"] * len(row["methods"]["rolling"]),
                    )
        self.assertEqual(
            missing, {k: r["origins"] for k, r in all_groups["gaps"].items()}
        )
        self.assertEqual(len(paired), 17)
        self.assertEqual(sum(r["scored"] for r in paired), 8729)
        self.assertEqual(sum(r["scored"] for r in all_groups["gaps"].values()), 92929)

    def test_band_boundaries(self):
        from gift_bands import classify

        self.assertEqual(
            [classify(y, [2, 3]) for y in range(1, 5)],
            ["below", "covered", "covered", "above"],
        )
        with self.assertRaises(ValueError):
            classify(1, [2, 1])
