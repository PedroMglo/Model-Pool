"""An externally selected rule or pair must survive planning and execution unchanged."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import Inputs, PoolError, Request
from model_pool_mcp.graph import validate
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


def fixed():
    return {
        "values": list(range(48)),
        "period": 4,
        "horizon": 2,
        "forecast_mode": "seasonal_fixed",
        "forecast_members": ["last", "level_transfer"],
    }


class FixedTests(unittest.TestCase):
    def test_expanding_median_calibrates_only_on_completed_cycles(self):
        x = dict(fixed(), forecast_members=["history_median"])
        result = forecast(x)
        self.assertEqual(result["forecast"], [22, 23])
        # Errors on the linear series are 14, 14, 16, 16, ... 24, 24.
        self.assertEqual(result["validation_mae"], {"history_median": 19})
        self.assertEqual(result["empirical_band"], [[-2, 46], [-1, 47]])
        x["values"] = [999] * 3 + x["values"]
        self.assertEqual(forecast(x)["forecast"], [22, 23])
        x["values"] += [48, 49, 50, 51]
        self.assertEqual(forecast(x)["forecast"], [24, 25])

    def test_fixed_pair_with_long_and_short_histories(self):
        x = dict(fixed(), forecast_members=["seasonal_median", "history_median"])
        result = forecast(x)
        self.assertEqual(result["forecast"], [31, 32])
        self.assertEqual(
            result["validation_mae"], {"seasonal_median": 8, "history_median": 19}
        )
        validate("forecast", result, Inputs(**x))
        with self.assertRaises(ValueError):
            Inputs(**dict(x, forecast_mode="seasonal_pair"))

    def test_components_and_band(self):
        for rules, points in (
            (["last"], [47, 47]),
            (["seasonal_naive"], [44, 45]),
            (["seasonal_median"], [40, 41]),
            (["level_transfer"], [48, 49]),
            (["last", "level_transfer"], [47.5, 48]),
        ):
            result = forecast(dict(fixed(), forecast_members=rules))
            self.assertEqual(result["forecast"], points)
            self.assertEqual(
                result["empirical_band"],
                [[2 * points[0] - 48, 48], [2 * points[1] - 49, 49]],
            )
            self.assertEqual(list(result["validation_mae"]), rules)
            self.assertEqual(result["selection"]["origins"], list(range(24, 48, 2)))

    def test_require_distinct_rules(self):
        for rules in (
            None,
            [],
            ["analog"],
            ["last"] * 2,
            ["last", "seasonal_naive", "level_transfer"],
        ):
            x = dict(fixed(), forecast_members=rules)
            with self.assertRaises(ValueError):
                Inputs(**x)
            with self.assertRaises(PoolError):
                forecast(x)
        with self.assertRaises(ValueError):
            Inputs(**dict(fixed(), forecast_mode="rolling"))
        with self.assertRaises(PoolError):
            forecast(fixed(), omit=["last"])

    def test_tampering(self):
        x = fixed()
        for key in (
            "weights",
            "forecast",
            "selection",
            "empirical_band",
            "validation_mae",
            "method",
        ):
            result = forecast(x)
            result[key] = {}
            with self.assertRaises(PoolError):
                validate("forecast", result, Inputs(**x))

    def test_graph(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            x = dict(fixed(), scenario_bounds=[0, 46])
            req = Request(
                capabilities=["forecast", "capacity_plan"],
                inputs=dict(x, capacity=47.5),
            )
            plan = preview(req)
            self.assertEqual(
                plan["planning"]["seasonal_selection"]["fixed"], x["forecast_members"]
            )
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(
                out["result"]["forecast"]["scenario"]["forecast"], [46, 46]
            )
            self.assertEqual(out["result"]["capacity_plan"]["exceeded_steps"], [2])
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertEqual(
                [r["id"] for r in out["evidence"][0]["provenance"]["participants"]],
                x["forecast_members"],
            )
            for kw in (
                {"values": x["values"][1:]},
                {"horizon": 5},
                {"period": None},
            ):
                req = Request(capabilities=["forecast"], inputs={**x, **kw})
                self.assertNotEqual(preview(req)["status"], "preview")
                self.assertFalse(execute(req)["execution"]["steps"])
