"""Verify the frozen short-horizon transfer and the fidelity of direct replays."""

import json
import unittest
from unittest.mock import patch

import promotion_review
import tourism_audit as audit
import tourism_score as score
import tourism_trial as trial
from additional_records import tourism
from check import HERE, digest
from test_duo import sequence

from model_pool_mcp.statistics import forecast


class Tourism(unittest.TestCase):
    def test_strict_pair_comparison(self):
        self.assertEqual(audit.error([0, 5], [0, -5]), (5, 100))
        self.assertEqual(audit.classify(5, 6, 4), "better_than_both")
        self.assertEqual(audit.classify(5, 6, 5), "tied_best")
        self.assertEqual(audit.classify(5, 6, 5.5), "other")
        self.assertEqual(audit.classify(5, 6, 7), "worse_than_both")

    def test_independent_recount(self):
        report = json.loads((HERE / "results/tourism-audit.json").read_text())
        self.assertEqual(report["results"], digest(audit.REPORT))
        self.assertEqual(report["script"], digest(HERE / "tourism_audit.py"))
        for r in report["totals"].values():
            self.assertEqual(r["calls"], sum(r["cases"].values()) * len(trial.MODES))
            for counts in r["active"].values():
                self.assertEqual(
                    sum(counts.values()) - counts["better_than_all_fixed"],
                    r["cases"]["paired"],
                )
                self.assertLessEqual(
                    counts["better_than_all_fixed"], counts["better_than_both"]
                )

    def test_no_targets_in_inputs(self):
        for f, spec in trial.SOURCES.items():
            p = spec["period"]
            raw = ",".join(map(str, range(20 * p + 3)))
            with (
                patch.object(trial, "digest", return_value=spec["sha256"]),
                patch.object(trial.m4, "lines", return_value=[("T1", raw)]),
            ):
                _, history, future = next(trial.records(f))
                self.assertIsNone(future)
                self.assertEqual(history, list(range(3, 18 * p + 3)))
                self.assertEqual(
                    next(trial.records(f, score=True))[2],
                    list(range(18 * p + 3, 18 * p + 3 + p // 2)),
                )

    def test_scale_and_direction(self):
        self.assertEqual(score.losses([0, 5], [0, -5]), {"mae": 5, "smape": 100})
        self.assertEqual(score.losses([3], [1]), {"mae": 2, "smape": 100})

    def test_fixed_replay(self):
        p = 4
        seq, rows = sequence(p)
        x = seq[: 18 * p]
        arms = rows[0]["results"]
        del arms["prequential"]
        for m in trial.FIXED:
            r = forecast(
                {
                    "values": x,
                    "period": p,
                    "horizon": 2,
                    "forecast_mode": "seasonal_fixed",
                    "forecast_members": [m],
                }
            )
            arms[m] = {
                **arms[trial.SINGLE],
                "point": r["forecast"],
                "selection": r["selection"],
                "method": r["method"],
                "band": r["empirical_band"],
            }
        score.audit(x, p, arms, True)
        arms["history_median"]["point"][0] += 1
        with self.assertRaisesRegex(ValueError, "Fixed forecast"):
            score.audit(x, p, arms, True)

    def test_frozen_population(self):
        pin = json.loads(trial.PLAN.read_text())
        self.assertEqual(
            [len(pin["inventory"][k]["included"]) for k in ("monthly", "quarterly")],
            [292, 342],
        )
        self.assertEqual(pin["helpers"], {k: digest(HERE / k) for k in pin["helpers"]})
        self.assertEqual(pin["modes"], list(trial.MODES))

    def test_ledger(self):
        records = list(tourism())
        self.assertEqual(len(records), 18)
        review = promotion_review.summarize(records)
        self.assertFalse(review["individual_passes"])
        self.assertEqual(len(review["continuous_diagnostics"]), 2)
        for group in review["continuous_diagnostics"]:
            self.assertEqual(len(group["eligible"]), 9)
            self.assertIn(group["metric"], ("monthly_smape", "quarterly_smape"))
