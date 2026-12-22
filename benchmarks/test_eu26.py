"""Audit transfer without reading the raw data or loading model weights."""

import json
import unittest
from unittest.mock import patch

import eu26_score as score
import eu26_trial as trial
from additional_records import european_forecasts
from check import HERE, digest
from test_duo import sequence

from model_pool_mcp.statistics import forecast


class Transfer(unittest.TestCase):
    def test_eligibility(self):
        def dim(keys):
            return {"category": {"index": {k: i for i, k in enumerate(keys)}}}

        geo = ["BE", "AT", "IT", "EL"]
        axes = {
            "freq": dim(["Q"]),
            "type": dim(["A"]),
            "geo": dim(geo),
            "time": dim([f"{y}-Q{i}" for y in range(2000, 2026) for i in range(1, 5)]),
        }
        data = {
            "dimension": axes,
            "id": list(axes),
            "size": [1, 1, 4, 104],
            "value": {str(i): i for i in range(1, 416)},
            "status": {"104": "ep", "105": "b", "208": "n", "321": "c"},
        }
        spec = {"filters": {"freq": "Q", "geo": "PT"}, "axis": "type", "primary": "A"}
        with patch.dict(trial.SPEC, cohort=geo[::-1]):
            p, inventory, series = trial.extract(data, spec)
            self.assertEqual(p, 4)
            self.assertEqual(series, {"AT": list(range(104, 208))})
            self.assertEqual(inventory["AT"]["flags"], {"ep": 1, "b": 1})
            self.assertEqual(inventory["BE"]["missing"], 1)
            data["status"]["1"] = "?"
            with self.assertRaisesRegex(ValueError, "status"):
                trial.extract(data, spec)

    def test_blind_replay(self):
        p = 4
        seq, rows = sequence(p)
        key = "consumption"
        for row in rows:
            t = row["t"]
            for name, choice in zip(trial.FIXED, trial.SPEC["fixed"][key], strict=True):
                inputs = {
                    "values": seq[t - 18 * p : t],
                    "horizon": 2,
                    "period": p,
                    "forecast_mode": "seasonal_fixed",
                    "forecast_members": choice.split("+"),
                }
                r = forecast(inputs)
                row["results"][name] = {
                    **row["results"]["rolling"],
                    "selection": r["selection"],
                    "method": r["method"],
                    "point": r["forecast"],
                    "band": r["empirical_band"],
                }
        out = score.evaluate(key, seq, p, rows)
        self.assertEqual(
            out["methods"]["fixed_single"]["mae"],
            out["methods"]["level_transfer"]["mae"],
        )
        for field in ("point", "band", "selection"):
            arm = rows[-1]["results"]["fixed_pair"]
            old = arm[field]
            arm[field] = []
            with self.assertRaises(ValueError):
                score.evaluate(key, seq, p, rows)
            arm[field] = old

    def test_zero_control_kept_in_counts(self):
        def row(a, b):
            return {
                k: {"mae": x, "annual": [x] * 8}
                for k, x in zip("ab", (a, b), strict=True)
            }

        summary = score.contrast(
            {"A": row(0, 0), "B": row(1, 0), "C": row(1, 2)}, "a", "b"
        )
        self.assertEqual(
            (summary["wins"], summary["ties"], summary["losses"]), (1, 1, 1)
        )
        self.assertEqual(summary["relative_n"], 1)
        self.assertEqual(summary["saved_percent"], 50)
        self.assertIsNone(summary["interval"])

    def test_receipt(self):
        data = json.loads((HERE / "results/eu26.json").read_text())
        self.assertEqual(digest(trial.PLAN), data["receipt"]["plan"])
        actual = score.aggregate(data["results"])
        expected = data["summary"]
        # Float summation in the sealed bootstrap differs between CPython
        # 3.11 and 3.12. Only its two interval endpoints can vary.
        for source, group in actual.items():
            for name, row in group["comparisons"].items():
                reference = expected[source]["comparisons"][name]
                for a, b in zip(
                    row.pop("interval"), reference.pop("interval"), strict=True
                ):
                    self.assertAlmostEqual(a, b, delta=1e-13)
        self.assertEqual(actual, expected)
        records = list(european_forecasts())
        self.assertEqual(len(records), 65 * 18)
        direct = [r for r in records if r.scope.channel == "analyze"]
        self.assertEqual(len(direct), 65 * 7)
        self.assertEqual(sum(r.cases for r in direct), 7280)
        self.assertTrue(
            all(r.decisions.accepted == 0 and r.decisions.traced == 16 for r in direct)
        )
        for key, n in (("milk", 16), ("labour", 23), ("consumption", 26)):
            self.assertEqual(data["summary"][key]["countries"], n)
            scores = data["development"][key]
            self.assertEqual(
                trial.SPEC["fixed"][key],
                [
                    min((k for k in scores if ("+" in k) == pair), key=scores.get)
                    for pair in (False, True)
                ],
            )

    def test_sensitivity(self):
        import eu26_sensitivity as stress

        summary = json.loads((HERE / "results/eu26-sensitivity.json").read_text())
        self.assertEqual(stress.score(), summary)
        original = json.loads(stress.INPUT.read_text())
        for key, methods in summary["results"].items():
            for case, name in (
                ("pair_vs_single", "seasonal_pair_vs_seasonal_single"),
                ("pair_vs_default", "seasonal_pair_vs_rolling"),
                ("fixed_vs_fixed", "fixed_pair_vs_fixed_single"),
            ):
                prior = original["summary"][key]["comparisons"][name]
                self.assertEqual(len(methods[case]), 10)
                for k, v in methods[case]["all"].items():
                    self.assertAlmostEqual(v, prior[k])
            self.assertTrue(
                all(v["saved_percent"] > 0 for v in methods["pair_vs_single"].values())
            )
        self.assertLess(
            summary["results"]["consumption"]["fixed_vs_fixed"]["without_2020_2021"][
                "saved_percent"
            ],
            0,
        )
