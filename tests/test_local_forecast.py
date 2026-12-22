import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.errors import PoolError as WorkerError
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


class LocalForecast(unittest.TestCase):
    def test_one_less_expert(self):
        for size in (5, 25, 32, 1024):
            data = {"values": [i % 7 + i for i in range(size)], "horizon": 14}
            full = forecast(data)
            self.assertIn("linear_trend", full["validation_mae"])
            local = forecast({**data, "forecast_mode": "local"})
            self.assertEqual(local, forecast(data, omit=("linear_trend",)))
            self.assertNotIn("linear_trend", local["validation_mae"])
            self.assertEqual(len(local["forecast"]), 14)

    def test_worker_contract_and_reuse(self):
        self.assertIs(PoolError, WorkerError)
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            req = Request(
                capabilities=["forecast", "capacity_plan"],
                inputs={
                    "values": list(range(60)),
                    "period": 7,
                    "horizon": 3,
                    "capacity": 62,
                    "forecast_mode": "local",
                },
            )
            self.assertEqual(preview(req)["planning"]["forecast_mode"], "local")
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["execution"]["steps"].count("forecast"), 1)
            self.assertEqual(out["execution"]["models_loaded"], 0)
            p = out["operations"][0]["provenance"]
            self.assertEqual(p["forecast_mode"], "local")
            self.assertNotIn("linear_trend", {x["id"] for x in p["participants"]})
