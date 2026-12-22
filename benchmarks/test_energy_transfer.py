"""Audit published aggregates and guard the independent rolling-origin check."""

import json
import unittest
from unittest.mock import patch

import additional_records as ledger
import energy_audit as oracle
import energy_conflicts as conflicts
import energy_score as score
import energy_transfer as trial
from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / "results" / (name + ".json")).read_text())


class Transfer(unittest.TestCase):
    def test_population(self):
        rows = list(ledger.energy_transfer())
        self.assertEqual(len(rows), 4)
        self.assertEqual({r.scope.origin for r in rows}, {"tetouan", "steel"})
        plan = json.loads(trial.PLAN.read_text())
        self.assertEqual(plan["lock"], LOCK)
        for k, r in plan["population"].items():
            self.assertEqual(r["tail"], 0)
            self.assertEqual(r["cases"], 1320 if k == "steel" else 1316)
            self.assertEqual(r["hours"], 840 + 6 * r["cases"])
        self.assertEqual(sum(r.cases for r in rows), 10536)
        for r in rows:
            self.assertEqual(r.decisions.failures, 0)
            self.assertEqual(r.decisions.traced, r.cases)
            self.assertEqual(r.decisions.selected_correctly, r.cases)
            self.assertEqual(r.decisions.forbidden_operations, 0)
            self.assertEqual(r.decisions.deterministic_model_calls, 0)
            self.assertEqual(r.decisions.exact_generation, 0)

    def test_missing_audit_rejected(self):
        data = read("energy-transfer")
        data["origins"]["steel"]["timing"]["capacity_alert"]["refusals"] -= 1
        with (
            patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
            self.assertRaisesRegex(ValueError, "Energy audit"),
        ):
            list(ledger.energy_transfer())

    def test_marginal_error_rejected(self):
        data = read("energy-transfer")
        data["origins"]["tetouan"]["comparisons"]["1"]["against"]["point"]["lost"] += 1
        with (
            patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
            self.assertRaisesRegex(ValueError, "Alert marginal gain"),
        ):
            list(ledger.energy_transfer())

    def test_independent_reconstruction(self):
        checks = read("energy-audit")
        self.assertEqual(checks["protocol"], LOCK)
        self.assertEqual(
            checks["source"], digest(HERE / "results/energy-transfer.json")
        )
        self.assertEqual(checks["adapter"], digest(HERE / "energy_audit.py"))
        main = read("energy-transfer")
        self.assertEqual(set(checks["series"]), set(main["series"]))
        for k, r in checks["series"].items():
            n = main["series"][k]["cases"]
            counts = r["counts"]
            self.assertEqual(counts["eligible"], n)
            self.assertEqual(counts["point_within_tolerance"], n)
            self.assertEqual(counts["decisions"], n * 3)
            self.assertEqual(counts["agreed"], n * 3)
            self.assertEqual(counts["same_rule"], n * 3)
            self.assertLessEqual(r["max_abs_error"], 1e-8)
            self.assertEqual(r["discrepancies"], {})
            for field in ("flags_checked", "loss_checked"):
                self.assertEqual(counts[field], 30 * n)
            patterns = {
                name[8:]: value
                for name, value in counts.items()
                if name.startswith("pattern_")
            }
            self.assertEqual(sum(patterns.values()), n)
            self.assertEqual(
                sum(v for pattern, v in patterns.items() if "10" in pattern),
                counts["reversals"],
            )
            switches = main["series"][k]["switches"]
            self.assertEqual(
                counts["reversals"],
                switches["1-5-reversal"] + switches["5-20-reversal"],
            )

    def test_oracle_does_not_consume_the_future(self):
        seq = [(i * 13) % 67 for i in range(846)]
        records = oracle.point_estimates(seq, 61)
        seq[-6:] = [1000000] * 6
        alt = oracle.point_estimates(seq, 61)
        self.assertNotEqual(records[-1][-1], alt[-1][-1])
        self.assertEqual(oracle.reconstruct(records, 61), oracle.reconstruct(alt, 61))

    def test_ablation_and_failures(self):
        d = {
            "selected": "point",
            "alert": True,
            "flags": dict.fromkeys(trial.RULES, False),
            "loss": dict.fromkeys(trial.RULES, 0),
        }
        d["flags"]["point"] = True
        data = {
            "capacity_alert": {"decisions": {"5": d}},
            "capacity_cost": {"alert": False},
        }
        report = score.compare([(True, data), (False, data)], 5)
        self.assertEqual(report["methods"]["without_point"]["cost"], 5)
        self.assertEqual(report["methods"]["without_band"]["cost"], 1)
        self.assertEqual(report["against"]["capacity_cost"]["lost"], 1)
        self.assertEqual(report["against"]["capacity_cost"]["recovered"], 1)
        data["capacity_alert"] = {"error": "timeout"}
        failed = score.compare([(True, data)], 5)
        self.assertIsNone(failed["methods"]["capacity_alert"]["cost"])
        self.assertEqual(failed["methods"]["without_point"]["failed"], 1)

    def test_conflict_population(self):
        main = read("energy-transfer")
        data = read("energy-conflicts")
        self.assertEqual(data["source"], digest(HERE / "results/energy-transfer.json"))
        self.assertEqual(data["adapter"], digest(HERE / "energy_conflicts.py"))
        for k, r in data["results"].items():
            baseline = main["origins"][k]
            original = baseline["comparisons"]["5"]["methods"]["capacity_alert"]
            self.assertEqual(set(r), set(conflicts.METHODS))
            for field in ("tp", "fp", "tn", "fn"):
                self.assertEqual(original[field], r["all"][field])
            for name in conflicts.METHODS:
                row = r[name]
                self.assertEqual(row["eligible"], baseline["cases"])
                self.assertEqual(
                    row["tp"] + row["fn"] + row["review_positive"], baseline["excesses"]
                )
                self.assertEqual(
                    row["tn"] + row["fp"] + row["review_negative"],
                    baseline["cases"] - baseline["excesses"],
                )
            coverage = [r[name]["decided_fraction"] for name in conflicts.METHODS]
            self.assertEqual(coverage, sorted(coverage, reverse=True))
            self.assertEqual(
                r["stable"]["review_positive"] + r["stable"]["review_negative"],
                sum(
                    baseline["switches"][key]
                    for key in ("1-5-reversal", "5-20-reversal")
                ),
            )

    def test_reversal_abstains(self):
        flags = dict.fromkeys(trial.RULES, True)
        claims = {
            "1": {"alert": True},
            "5": {"alert": True, "flags": flags},
            "20": {"alert": False},
        }
        self.assertEqual([k for k, v in conflicts.screen(claims).items() if v], ["all"])
        claims["20"]["alert"] = True
        flags["analog"] = False
        self.assertEqual(
            [k for k, v in conflicts.screen(claims).items() if v], ["all", "stable"]
        )

    def test_price_stability_replay(self):
        data = read("energy-stability")
        base = read("energy-transfer")
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "energy_stability.py"))
        self.assertEqual(data["source"], digest(HERE / "results/energy-transfer.json"))
        self.assertEqual(set(data["origins"]), set(base["origins"]))
        for name, row in data["origins"].items():
            old = base["origins"][name]
            n = old["cases"]
            counts = row["counts"]
            self.assertEqual(counts["cases"], n)
            self.assertEqual(sum(row["choices"].values()), n)
            self.assertTrue(set(row["choices"]) <= set(oracle.RULES))
            self.assertEqual(counts["score_checks"], n * len(oracle.RULES))
            self.assertLessEqual(row["max_score_error"], 1e-14)
            self.assertEqual(counts["reversals"], 0)
            self.assertEqual(
                counts["old_reversals"],
                sum(v for k, v in old["switches"].items() if k.endswith("-reversal")),
            )
            self.assertEqual(set(row["prices"]), {"1", "5", "20"})
            for key, r in row["prices"].items():
                prior = old["comparisons"][key]["methods"]["capacity_alert"]
                self.assertEqual(r["tp"] + r["fn"], old["excesses"])
                self.assertEqual(r["fp"] + r["tn"], n - old["excesses"])
                self.assertEqual(r["changed"], r["recovered"] + r["lost"])
                self.assertEqual(
                    r["recovered"] - r["lost"],
                    prior["fp"] + prior["fn"] - r["fp"] - r["fn"],
                )
                self.assertEqual(r["cost"], int(key) * r["fn"] + r["fp"])
                self.assertAlmostEqual(r["precision"], r["tp"] / (r["tp"] + r["fp"]))
                self.assertAlmostEqual(r["recall"], r["tp"] / old["excesses"])
            for field in ("tp", "fp"):
                values = [row["prices"][str(p)][field] for p in (1, 5, 20)]
                self.assertEqual(values, sorted(values))
