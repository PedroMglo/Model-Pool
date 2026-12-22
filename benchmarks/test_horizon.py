"""Cross-check the Portuguese monthly supplement without the local data files."""

import json
import unittest

import horizon_long
import horizon_score as score
import horizon_trial as trial
import horizon_value
import promotion_review
from additional_records import monthly_forecasts
from check import HERE, digest


class Horizon(unittest.TestCase):
    def test_blend_accounting(self):
        data = json.loads((HERE / "results/horizon-value.json").read_text())
        self.assertEqual(data["adapter"], digest(HERE / "horizon_value.py"))
        self.assertEqual(data["plan"], digest(trial.PLAN))
        self.assertEqual(data["control"], digest(horizon_long.PLAN))
        self.assertEqual(set(data["results"]), {"tour", "industry"})
        for sources in data["results"].values():
            self.assertEqual(set(sources), {"72", "144"})
            for case in sources.values():
                self.assertEqual(sum(case["individual_choices"].values()), 56)
                self.assertEqual(
                    set(case["mae"]),
                    {
                        "phase",
                        "best_on_history",
                        *horizon_value.MEMBERS,
                        *("without_" + m for m in horizon_value.MEMBERS),
                    },
                )
                delta = case["mae_saved_by_phase"]["best_on_history"]
                self.assertLessEqual(delta["improved"] + delta["worse"], case["blend"])
                for k, r in case["mae_saved_by_phase"].items():
                    self.assertAlmostEqual(
                        r["delta"], case["mae"][k] - case["mae"]["phase"]
                    )

    def test_long_controls_have_the_same_targets(self):
        long = json.loads((HERE / "results/horizon-long.json").read_text())
        plan = json.loads(horizon_long.PLAN.read_text())
        self.assertEqual(plan["adapter"], digest(HERE / "horizon_long.py"))
        self.assertEqual(plan["plan"], digest(trial.PLAN))
        self.assertEqual(long["seal"]["plan"], digest(horizon_long.PLAN))
        base = json.loads(score.RESULT.read_text())
        self.assertEqual(set(long["results"]), set(base["results"]))
        for name, methods in long["results"].items():
            self.assertEqual(set(methods), {"rolling", "phase"})
            policy = base["results"][name]["methods"]["prequential"]
            for row in methods.values():
                self.assertEqual(row["band"]["n"], 168)
                self.assertEqual(
                    row["band"]["covered"], sum(x["covered"] for x in row["by_lead"])
                )
                self.assertAlmostEqual(
                    row["mae_saved_by_policy"]["delta"], row["mae"] - policy["mae"]
                )

    def test_calendar_and_missing_value(self):
        dates = [f"{2000 + i // 12}-{1 + i % 12:02d}" for i in range(312)]
        axis = {"category": {"index": dict(zip(dates, range(312), strict=True))}}
        data = {
            "dimension": {"time": axis},
            "id": ["time"],
            "value": {str(i): i for i in range(312)},
        }
        self.assertEqual(trial.series(data, {}), list(range(312)))
        data["value"]["1"] = None
        with self.assertRaisesRegex(ValueError, "Observation"):
            trial.series(data, {})
        axis["category"]["index"][dates[1]] = 2
        with self.assertRaisesRegex(ValueError, "Monthly grid"):
            trial.series(data, {})

    def test_wins_alone_do_not_justify_a_team(self):
        results = [
            {"last": 3, "seasonal_naive": 2, "rolling": 1, "phase": 2}
            for _ in range(12)
        ]
        self.assertEqual(score.route(results, trial.MODES[:2]), "rolling")
        results[-1]["rolling"] = 25
        self.assertEqual(score.route(results, trial.MODES[:2]), "seasonal_naive")
        self.assertEqual(score.route(results, ()), "seasonal_naive")

    def test_replay_rejects_modified_band_or_method(self):
        rows = []
        for t in trial.STARTS:
            arm = {
                "point": [1] * 3,
                "band": [[1, 1]] * 3,
                "peak": 123,
                "seconds": 0.2,
                "parity": [True] * (3 if t in (144, 309) else 2),
            }
            arms = {"rolling": arm, "phase": arm}
            if t >= 144:
                arms["prequential"] = {
                    **arm,
                    "selection": {"prior_choices": ["last"] * 12},
                    "method": "last",
                }
            rows.append({"t": t, "results": arms, "elapsed": 1})
        values = [1] * 312
        records, _ = score.replay(values, rows)
        self.assertEqual(len(records), 56)
        current = rows[-1]["results"]["prequential"]
        current["band"] = [[0, 1]] * 3
        with self.assertRaisesRegex(ValueError, "Policy band"):
            score.replay(values, rows)
        current["method"] = "phase"
        with self.assertRaisesRegex(ValueError, "Policy replay"):
            score.replay(values, rows)

    def test_interval_penalty(self):
        r = score.band_score([(1, (1, 1)), (2, (0, 1)), (-2, (-1, 1))])
        self.assertEqual(r["covered"], 1)
        self.assertEqual(r["score"], 43 / 3)
        with self.assertRaisesRegex(ValueError, "Band"):
            score.band_score([(0, (1, 0))])

    def test_monthly_measurements_are_continuous(self):
        rows = list(monthly_forecasts())
        self.assertEqual(len(rows), 16)
        direct = [r for r in rows if r.scope.channel == "analyze"]
        self.assertEqual(len(direct), 6)
        self.assertTrue(
            all(
                r.decisions.precision is None and r.decisions.selection == 1
                for r in direct
            )
        )
        report = promotion_review.summarize(rows)
        self.assertFalse(report["individual_passes"])
        self.assertEqual(len(report["continuous_diagnostics"]), 2)
        for group in report["continuous_diagnostics"]:
            self.assertEqual(len(group["eligible"]), 3)
            self.assertEqual(group["metric"], "monthly_mae")
        data = json.loads(score.RESULT.read_text())
        self.assertEqual(data["receipt"]["plan"], digest(HERE / "horizon-plan.json"))
        for case in data["results"].values():
            methods = case["methods"]
            for k, row in methods.items():
                if k in score.POLICIES:
                    self.assertEqual(sum(row["choices"].values()), 56)
                if k != "prequential":
                    paired = row["mae_saved_by_policy"]
                    self.assertEqual((paired["n"], paired["units"]), (56, 14))
                    self.assertAlmostEqual(
                        paired["delta"], row["mae"] - methods["prequential"]["mae"]
                    )
