"""Preserve forecast origins and make every dropped observation visible."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.planner import eligible_intents
from model_pool_mcp.service import execute, preview


class ForecastHistory(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=work.name)
        env.start()
        self.addCleanup(env.stop)

    def test_tail_and_shared_forecast(self):
        values = [4, 5, 6, 7] * 4
        req = Request(
            capabilities=["forecast", "capacity_plan"],
            inputs={
                "forecast_history": [90, None, 10, None, *values],
                "period": 4,
                "capacity": 5,
                "horizon": 4,
            },
        )
        self.assertIn("forecast", eligible_intents(req).values())
        plan = preview(req)
        summary = {
            "supplied": 20,
            "missing": 2,
            "observations": 16,
            "discarded_prefix": 4,
        }
        self.assertEqual(plan["planning"]["history_window"], summary)
        result = execute(req)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["execution"]["steps"].count("forecast"), 1)
        self.assertEqual(result["execution"]["models_loaded"], 0)
        self.assertEqual(result["evidence"][0]["location"], summary)
        for key in ("forecast", "capacity_plan"):
            self.assertEqual(result["result"][key]["history_window"], summary)
        self.assertEqual(result["result"]["forecast"]["forecast"], values[:4])
        self.assertFalse(req.inputs.values)
        self.assertEqual(req.inputs.forecast_history[0], 90)

    def test_parity(self):
        data = {"forecast_history": [100, None, 1, 2, 3, 4, 5, 6]}
        control = execute(
            Request(capabilities=["forecast"], inputs={"values": [1, 2, 3, 4, 5, 6]})
        )["result"]
        for prompt in ("Prevê os próximos valores", "Forecast the next values"):
            r = ask(AskRequest(instruction=prompt, inputs=data))
            self.assertEqual(r["status"], "ok")
            self.assertEqual(r["result"]["history_window"]["discarded_prefix"], 2)
            for k in ("forecast", "validation_mae", "empirical_band"):
                self.assertEqual(r["result"][k], control[k])

    def test_refusals(self):
        for series, period in (
            ([1] * 9 + [None], None),
            ([None] * 8, None),
            ([None] + [1] * 4, None),
            ([None] + [1] * 11, 4),
        ):
            req = Request(
                capabilities=["forecast"],
                inputs={"forecast_history": series, "period": period},
            )
            for action in (preview, execute):
                out = action(req)
                self.assertEqual(out["error"]["code"], "insufficient_data")
                self.assertEqual(out["execution"]["steps"], [])

    def test_nonforecast_and_mixed_sources(self):
        with self.assertRaises(ValueError):
            Inputs(forecast_history=[None], values=[1])
        with self.assertRaises(ValueError):
            Inputs(values=[1, None])
        with self.assertRaises(ValueError):
            Inputs(forecast_history=[1] * 1025)
        for caps in (["stats"], ["forecast", "stats"], ["anomalies"]):
            out = execute(
                Request(
                    inputs={"forecast_history": [None, 1, 2, 3, 4, 5]},
                    capabilities=caps,
                )
            )
            self.assertEqual(out["error"]["code"], "unsupported_combination")
            self.assertEqual(out["execution"]["steps"], [])
