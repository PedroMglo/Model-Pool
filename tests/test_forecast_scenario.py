"""Bounds supplied by a caller must never rewrite historical evidence."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


class Scenario(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=home.name)
        env.start()
        self.addCleanup(env.stop)
        self.data = {"values": [4, 5, 6, 7] * 6, "period": 4, "horizon": 4}

    def test_capacity_no_hidden_effect(self):
        req = Request(
            capabilities=["capacity_plan", "forecast"],
            inputs={**self.data, "scenario_bounds": [5, 6], "capacity": 6},
        )
        plan = preview(req)
        self.assertFalse(plan["planning"]["scenario"]["verified"])
        self.assertFalse(plan["execution"]["steps"])
        answer = execute(req)
        self.assertEqual(answer["status"], "ok")
        self.assertEqual(answer["execution"]["steps"].count("forecast"), 1)
        self.assertEqual(answer["execution"]["models_loaded"], 0)
        self.assertEqual(answer["execution"]["generative_calls"], 0)
        self.assertEqual(
            answer["evidence"][0]["location"]["scenario_source"],
            "inputs.scenario_bounds",
        )
        result = answer["result"]
        self.assertEqual(result["forecast"]["scenario"]["forecast"], [5, 5, 6, 6])
        self.assertEqual(result["forecast"]["scenario"]["changed_steps"], [1, 4])
        self.assertEqual(result["capacity_plan"]["scenario"]["headroom"], [1, 1, 0, 0])
        self.assertEqual(result["capacity_plan"]["scenario"]["exceeded_steps"], [])
        self.assertEqual(result["capacity_plan"]["exceeded_steps"], [4])
        for cap in ("forecast", "capacity_plan"):
            self.assertIn("scenario_bounds", contracts()[cap])

    def test_neutral_single_sided_and_gap(self):
        original = forecast(self.data)
        self.assertNotIn("scenario", original)
        for bounds, expected in [
            ([None, None], [4, 5, 6, 7]),
            ([6, None], [6, 6, 6, 7]),
            ([None, 5], [4, 5, 5, 5]),
            ([9, 9], [9] * 4),
        ]:
            data = {**self.data, "scenario_bounds": bounds}
            result = forecast(data)
            for key in ("forecast", "empirical_band", "validation_mae", "weights"):
                self.assertEqual(result[key], original[key])
            self.assertEqual(result["scenario"]["forecast"], expected)
        inputs = {
            "forecast_history": [None, *self.data["values"]],
            "scenario_bounds": [0, 1],
            "period": 4,
            "horizon": 4,
        }
        for prompt in ("Prevê os próximos valores", "Forecast the next values"):
            out = ask(
                AskRequest(instruction=prompt, inputs=inputs, presentation="diagnostic")
            )
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"]["scenario"]["forecast"], [1] * 4)
            self.assertEqual(out["result"]["history_window"]["missing"], 1)

    def test_invalid_claims(self):
        for bounds in ([1], [2, 1], [0, 1, 2], [None, float("nan")]):
            with self.assertRaises(ValueError):
                Inputs(scenario_bounds=bounds)
        unrelated = Request(
            capabilities=["stats"], inputs={**self.data, "scenario_bounds": [0, 1]}
        )
        self.assertEqual(preview(unrelated)["error"]["code"], "unsupported_combination")
        inputs = Inputs(**self.data, scenario_bounds=[0, 5])
        for key, bad in (
            ("verified", True),
            ("forecast", [5] * 4),
            ("changed_steps", []),
        ):
            result = forecast(inputs.model_dump())
            result["scenario"][key] = bad
            with self.assertRaises(PoolError):
                validate("forecast", result, inputs)
