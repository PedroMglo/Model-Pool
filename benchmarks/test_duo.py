"""Audit disjoint seasonal choices, data indexing and evidence accounting."""

import json
import unittest
from random import Random

import duo_score as score
import duo_trial as trial
import promotion_review
from additional_records import seasonal_pairs
from check import HERE, digest

from model_pool_mcp.statistics import forecast


def sequence(p):
    rng = Random(72)
    seq = [rng.uniform(-5, 5) for _ in range(26 * p)]
    rows = []
    for t in range(18 * p, 26 * p, p // 2):
        arms = {}
        for k in trial.MODES:
            a = forecast(
                {
                    "values": seq[t - 18 * p : t],
                    "period": p,
                    "horizon": p // 2,
                    "forecast_mode": k if k.startswith("seasonal_") else "rolling",
                }
            )
            arms[k] = {
                "seconds": 1.0,
                "peak": 100,
                "point": a["forecast"],
                "band": a["empirical_band"],
                "method": a["method"],
                "selection": a.get("selection"),
                "parity": [True] * (3 if t in (18 * p, 26 * p - p // 2) else 2),
            }
        rows.append({"t": t, "results": arms, "elapsed": 1.0})
    return seq, rows


class Transfer(unittest.TestCase):
    def test_slice_and_flags(self):
        def dim(keys):
            return {"category": {"index": {k: i for i, k in enumerate(keys)}}}

        axes = {
            "freq": dim(["Q"]),
            "type": dim(["A", "B", "C"]),
            "time": dim([f"{y}-Q{i}" for y in range(2000, 2026) for i in range(1, 5)]),
        }
        data = {
            "dimension": axes,
            "id": list(axes),
            "size": [1, 3, 104],
            "value": {str(i): i for i in range(1, 312)},
            "status": {"104": "p", "208": "n"},
        }
        spec = {"filters": {"freq": "Q"}, "axis": "type", "primary": "B"}
        p, inventory, series = trial.extract(data, spec)
        self.assertEqual(p, 4)
        self.assertEqual(series, {"B": list(range(104, 208))})
        self.assertEqual(inventory["B"]["provisional"], 1)
        self.assertEqual(inventory["A"]["missing"], 1)
        self.assertEqual(inventory["C"]["negligible"], 1)
        data["status"]["120"] = "n"
        with self.assertRaisesRegex(ValueError, "Primary missing"):
            trial.extract(data, spec)

    def test_paired_replay_and_bounds(self):
        for p in (4, 12):
            seq, rows = sequence(p)
            records = score.replay(seq, p, rows)
            self.assertTrue(any("+" in r["selection"] for r in records))
            rows[-1]["results"][score.PAIR]["band"][0][0] -= 1
            with self.assertRaisesRegex(ValueError, "Band replay"):
                score.replay(seq, p, rows)

    def test_missing_case_and_forged_decision(self):
        seq, rows = sequence(4)
        with self.assertRaisesRegex(ValueError, "Population"):
            score.replay(seq, 4, rows[:-1])
        rows[5]["results"][score.SINGLE]["selection"]["selected"] = ["fake"]
        with self.assertRaisesRegex(ValueError, "Selection"):
            score.replay(seq, 4, rows)

    def test_secondary_partitions_never_add_replications(self):
        rows = list(seasonal_pairs())
        self.assertEqual(len(rows), 130)
        direct = [r for r in rows if r.scope.channel == "analyze"]
        self.assertEqual(len(direct), 50)
        self.assertEqual(sum(r.scope.split == "evaluation" for r in direct), 15)
        self.assertEqual(
            {r.scope.origin for r in direct}, {"pt_milk", "pt_labour", "pt_consumption"}
        )
        audit = promotion_review.summarize(rows)
        self.assertFalse(audit["individual_passes"])
        self.assertEqual(len(audit["continuous_diagnostics"]), 3)
        for group in audit["continuous_diagnostics"]:
            self.assertEqual(len(group["eligible"]), 5)
            self.assertEqual(
                group["metric"],
                "quarterly_mae"
                if group["origin"] == "pt_consumption"
                else "monthly_mae",
            )

    def test_component_receipts(self):
        old = json.loads((HERE / "results/duo-dev.json").read_text())
        self.assertEqual(old["plan"], digest(trial.PLAN))
        self.assertEqual(old["adapter"], digest(HERE / "duo_dev.py"))
        self.assertEqual(old["base"], digest(HERE / "results/horizon.json"))
        self.assertEqual(old["long"], digest(HERE / "results/horizon-long.json"))
        for case in old["results"].values():
            self.assertEqual(sum(case["choices"].values()), 56)
            self.assertAlmostEqual(
                case["saved_vs_single"]["delta"],
                case["mae"][score.SINGLE] - case["mae"][score.PAIR],
            )
