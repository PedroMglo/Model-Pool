"""Audit the new application without access to the private prediction store."""

import unittest
from unittest.mock import patch

import additional_records as ledger
import mobility as study
import mobility_audit as audit
import mobility_score as score
import promotion_review as review
from check import HERE, LOCK, digest

from model_pool_mcp.statistics import forecast

RESULT = HERE / "results/mobility.json"
AUDIT = HERE / "results/mobility-audit.json"


class Methods(unittest.TestCase):
    def test_tail_and_inputs(self):
        for n, size, end in ((365, 41, 1), (731, 93, 3)):
            blocks = study.blocks(n)
            self.assertEqual(len(blocks), size)
            self.assertEqual(blocks[-1], (n - end, end))
            self.assertEqual(
                [j for t, h in blocks for j in range(t, t + h)], list(range(84, n))
            )
        first = list(range(91))
        self.assertEqual(study.capacity(first), 79)
        for mode in study.MODES:
            a = study.prediction(first, 84, 7, mode)
            b = study.prediction(first[:84] + [1000] * 7, 84, 7, mode)
            self.assertEqual(a, b)
            self.assertNotIn("labels", a)
            self.assertEqual(a["values"], first[:84])
            self.assertEqual(study.prediction(first, 91, 1, mode)["values"], first[7:])

    def test_single_rules_and_ablation(self):
        for h in (1, 3, 7):
            y = [(i * i + 5 * i) % 47 for i in range(84)]
            methods = {}
            for mode in study.MODES:
                result = forecast(study.prediction(y, 84, h, mode))
                methods[mode] = {
                    "point": result["forecast"],
                    "method": result["method"],
                    "band": result["empirical_band"],
                    "alert": max(result["forecast"]) > study.capacity(y),
                }
            arms = {k: p for k, p, _ in score.variants(y, 84, h, methods)}
            self.assertEqual(len(arms), 38)
            self.assertEqual(arms["single.last"], [y[-1]] * h)
            self.assertEqual(arms["single.seasonal_naive"], y[-7:][:h])
            self.assertEqual(
                arms["phase_peak.without.analog"], arms["single.level_transfer"]
            )
            methods["rolling"]["point"] = [-1] * h
            with self.assertRaisesRegex(ValueError, "divergence"):
                list(score.variants(y, 84, h, methods))

    def test_days_are_weighted_individually(self):
        rows = [
            score.decision([1, 4], [1, 3], 3, [[0, 1], [2, 4]]),
            score.decision([3], [6], 3, [[4, 8]]),
        ]
        data = score.aggregate(rows)
        self.assertEqual((data["fp"], data["fn"], data["loss"]), (1, 1, 6))
        self.assertAlmostEqual(data["mae"], 4 / 3)
        self.assertAlmostEqual(data["band_coverage"], 2 / 3)
        self.assertIsNone(score.aggregate(rows[:1])["precision"])
        self.assertEqual(score.marginal(rows, rows)["both_wrong"], 2)

    def test_service_boundaries(self):
        y = {0, 1, 1023, 1024, 1025, 8759}
        counts = audit.events(y, {1, 2, 99, 1024, 8759})
        self.assertEqual((counts["events"], counts["detected"]), (3, 3))
        self.assertEqual((counts["alerts"], counts["matched"]), (4, 3))
        self.assertEqual(counts["first_hit_offset_hours"], [1, 1, 0])
        self.assertEqual(audit.events(y, set())["detected"], 0)
        self.assertEqual(
            list(map(len, study.windows(list(range(8760))))), [1024] * 8 + [568]
        )


class Outcomes(unittest.TestCase):
    def test_receipt(self):
        rows = list(ledger.mobility())
        self.assertEqual(len(rows), 157)
        self.assertEqual(len({r.key for r in rows}), 157)
        direct = [r for r in rows if r.scope.channel == "analyze"]
        self.assertEqual(len(direct), 22)
        for r in direct:
            self.assertEqual(r.decisions.traced, r.cases)
            self.assertEqual(r.decisions.selection, 1)
            self.assertEqual(r.decisions.failures, 0)
            self.assertEqual(r.decisions.leaks, 0)
            self.assertGreater(r.resources.total_ms, 0)
            if r.scope.capability == "forecast":
                self.assertIsNone(r.decisions.precision)
                self.assertIn("precision", r.blockers())
            if r.scope.capability == "detect_anomalies":
                self.assertEqual(r.decisions.unambiguous, 1)
                self.assertEqual(r.cases, 8760)

    def test_cost_cannot_qualify_continuous_forecasts(self):
        rows = [
            r
            for r in ledger.mobility()
            if r.scope.capability == "forecast" and r.scope.channel == "analyze"
        ]
        report = review.summarize(rows)
        self.assertEqual(report["ready_for_review"], 0)
        self.assertFalse(report["individual_passes"])
        self.assertEqual(len(report["continuous_diagnostics"]), 2)
        for group in report["continuous_diagnostics"]:
            self.assertEqual(group["status"], "measured")
            self.assertEqual(len(group["eligible"]), 5)
        city = [r for r in rows if r.scope.origin == "capital"]
        bad = city[0].model_copy(update={"resources": None})
        group = review.resource_frontier([bad, *city[1:]], continuous=True)
        self.assertIn("missing_cost", group["excluded"][bad.key])
        with self.assertRaisesRegex(ValueError, "daily forecast"):
            review.resource_frontier(
                [r.model_copy(update={"metric": "alarm_f1"}) for r in city],
                continuous=True,
            )

    def test_audit(self):
        data, other = ledger.read(RESULT), ledger.read(AUDIT)
        self.assertEqual(other["protocol"], LOCK)
        self.assertEqual(other["adapter"], digest(HERE / "mobility_audit.py"))
        self.assertEqual(other["source"], digest(RESULT))
        self.assertEqual(sum(other["capital_hours_per_day"].values()), 731)
        self.assertEqual(
            sum(int(k) * v for k, v in other["capital_hours_per_day"].items()), 17379
        )
        for city, report in other["cities"].items():
            group = data["results"][city]
            for arm, record in report["methods"].items():
                row = group["methods"][arm]
                self.assertEqual(row["tp"] + row["fn"], report["events"])
                days = record["by_lead"]
                self.assertEqual(sum(x["days"] for x in days), row["days"])
                self.assertAlmostEqual(
                    sum(x["mae"] * x["days"] for x in days) / row["days"], row["mae"]
                )
        for arm, counts in other["service"].items():
            row = data["results"]["closures"]["methods"][arm]
            for key in ("events", "detected", "alerts", "matched"):
                self.assertEqual(row[key], counts[key])

    def test_drift(self):
        for fields in (
            ("capital", "usage", "local", "checks"),
            ("seoul", "methods", "phase", "loss"),
            ("closures", "methods", "temporal", "tp"),
            ("capital", "versus", "rolling", "local", "introduced"),
        ):
            data = ledger.read(RESULT)
            node = data["results"]
            for field in fields[:-1]:
                node = node[field]
            node[fields[-1]] += 1
            with (
                patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
                self.assertRaises(ValueError),
            ):
                list(ledger.mobility())

    def test_sensitivity(self):
        import mobility_sensitivity as replay

        path = HERE / "results/mobility-sensitivity.json"
        dataset = ledger.read(path)
        self.assertEqual(dataset["base"], digest(RESULT))
        self.assertEqual(dataset["adapter"], digest(HERE / "mobility_sensitivity.py"))
        first = list(range(91))
        self.assertEqual(
            replay.thresholds(first, 84), replay.thresholds(first[:84] + [9999] * 7, 84)
        )
        self.assertEqual(
            replay.thresholds(first, 91),
            {"fixed": 79, "recent_90": 82, "recent_95": 86, "recent_99": 90},
        )
        for city, profiles in dataset["cities"].items():
            for profile, r in profiles.items():
                self.assertEqual(r["methods"]["always"]["loss"], r["n"] - r["events"])
                self.assertEqual(r["methods"]["never"]["loss"], 5 * r["events"])
                for v in r["methods"].values():
                    self.assertEqual(v["tp"] + v["fn"], r["events"])
                    self.assertEqual(v["fp"] + v["tn"], r["n"] - r["events"])
                    self.assertEqual(v["loss"], v["fp"] + 5 * v["fn"])
                if profile == "fixed":
                    self.assertEqual(r["selection_changes"], 0)
                    for arm in study.MODES:
                        self.assertGreater(
                            r["methods"][arm]["loss"], r["methods"]["always"]["loss"]
                        )
            self.assertLess(
                profiles["recent_95"]["events"], profiles["fixed"]["events"]
            )
            self.assertEqual(
                profiles["recent_95"]["selection_changes"],
                50 if city == "capital" else 18,
            )
        self.assertIsNone(
            dataset["cities"]["seoul"]["fixed"]["methods"]["rolling"]["specificity"]
        )


class Bands(unittest.TestCase):
    def test_completed_history_and_tails(self):
        import mobility_bands as bands

        history = [[i * 7 + j + 1 for j in range(7)] for i in range(12)]
        limits = bands.prior_bands([0], history)
        self.assertEqual(limits, {"daily": [[-76, 76]], "weekly": [[-77, 77]]})
        self.assertEqual(bands.prior_bands([0], [[10000] * 7, *history]), limits)
        for incomplete in (history[1:], history[:-1] + [[2, 1]]):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                bands.prior_bands([1], incomplete)

        def evaluate_tail(value):
            full = [([1] * 7, {"point": [0] * 7, "band": [[0, 1]] * 7})] * 13
            return bands.evaluate([*full, ([value], {"point": [0], "band": [[0, 1]]})])

        for value in (1, 101):
            result = evaluate_tail(value)
            self.assertEqual(result["full"]["complete_weeks"], 13)
            for name, row in result["paired"].items():
                self.assertEqual(row["days"], 8)
                self.assertEqual(row["all_seven_covered"], 1)
                self.assertEqual(row["above"], int(value > 1))
                width = 1 if name == "published" else 2
                self.assertEqual(row["mean_width"], width)
                self.assertEqual(row["mean_score"], width + 20 * (value - 1) / 8)
        self.assertEqual(bands.score(-1, [1, 3])["score"], 42)
        with self.assertRaises(ValueError):
            bands.score(2, [3, 1])

    def test_archived_bands(self):
        artifact = ledger.read(HERE / "results/mobility-bands.json")
        self.assertEqual(artifact["adapter"], digest(HERE / "mobility_bands.py"))
        self.assertEqual(artifact["protocol"], LOCK)
        self.assertEqual(artifact["source"], digest(RESULT))
        self.assertEqual(artifact["audit"], digest(AUDIT))
        original = ledger.read(RESULT)["results"]
        for city, methods in artifact["cities"].items():
            self.assertEqual(set(methods), set(study.MODES))
            for mode, report in methods.items():
                reference = original[city]["methods"][mode]
                full = report["full"]
                self.assertEqual(full["days"], reference["days"])
                self.assertEqual(
                    full["covered"] / full["days"], reference["band_coverage"]
                )
                for key, row in {"full": full, **report["paired"]}.items():
                    self.assertEqual(
                        row["days"], full["days"] - (84 if key != "full" else 0)
                    )
                    self.assertEqual(row["complete_weeks"], row["days"] // 7)
                    self.assertLessEqual(row["all_seven_covered"] * 7, row["covered"])
                    self.assertLessEqual(
                        row["complete_weeks"] - row["all_seven_covered"],
                        row["days"] - row["covered"],
                    )
                    self.assertEqual(
                        row["days"], row["above"] + row["below"] + row["covered"]
                    )
                    for field in ("days", "above", "below", "covered"):
                        self.assertEqual(
                            sum(r[field] for r in row["by_lead"]), row[field]
                        )
                    for field in ("mean_width", "mean_score"):
                        self.assertAlmostEqual(
                            sum(r[field] * r["days"] for r in row["by_lead"])
                            / row["days"],
                            row[field],
                        )
