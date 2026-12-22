"""Forecast decisions must precede the corresponding observations."""

import os
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.prequential import choose, origins, validate_selection
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


def inputs():
    return {
        "period": 4,
        "horizon": 2,
        "forecast_mode": "prequential",
        "values": [3, 1, 7, 5] * 18,
    }


class Routing(unittest.TestCase):
    def test_exact_history_and_limits(self):
        self.assertEqual(list(origins(72, 4, 2)), list(range(24, 73, 2)))
        for args in [(71, 4, 2), (200, 4, 5), (100, None, 1)]:
            with self.assertRaises(PoolError):
                origins(*args)
        x = inputs()
        x["values"].pop()
        req = Request(capabilities=["forecast"], inputs=x)
        self.assertNotEqual(preview(req)["status"], "preview")
        with self.assertRaises(PoolError):
            forecast(x)

    def test_team_needs_both_gains_and_prefers_simple_on_ties(self):
        errors = {
            "last": [4] * 12,
            "seasonal_naive": [3] * 12,
            "rolling": [0] * 7 + [4] * 5,
            "phase": [0] * 8 + [9] * 4,
        }
        self.assertEqual(choose(errors)[0], "seasonal_naive")
        errors["phase"][-1] = 8
        self.assertEqual(choose(errors)[0], "phase")
        errors["rolling"][7] = 0
        self.assertEqual(choose(errors)[0], "rolling")

    def test_seasonal_control_uses_latest_cycle(self):
        x = inputs()
        x["values"] = list(range(72))
        r = forecast(x, omit=("rolling", "phase"), research=True)
        self.assertEqual(r["candidates"]["seasonal_naive"], [68, 69])

    def test_prefixes_include_no_outcomes(self):
        x = inputs()
        x["values"] = list(range(72))
        with patch(
            "model_pool_mcp.prequential.predict",
            return_value={"last": [0, 0], "seasonal_naive": [0, 0]},
        ) as predictor:
            r = forecast(x, omit=("phase", "rolling"))
        self.assertEqual(
            [c.args[0] for c in predictor.call_args_list],
            [x["values"][t - 24 : t] for t in range(24, 73, 2)],
        )
        self.assertEqual(r["empirical_band"], [[-68, 68], [-69, 69]])
        self.assertEqual(r["selection"]["prior_choices"], ["last"] * 12)

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_disjoint_replay_and_scenario(self):
        x = inputs()
        x["values"] = [i * i % 11 + (i // 7) for i in range(72)]
        r = forecast(x, research=True)
        for i, t in enumerate(r["selection"]["origins"]):
            prior = [0] * (72 - t) + x["values"][:t]
            self.assertEqual(
                forecast(dict(x, values=prior))["method"],
                r["selection"]["prior_choices"][i],
            )
        limited = forecast(dict(x, scenario_bounds=[0, 0]))
        self.assertEqual(limited["forecast"], r["forecast"])
        self.assertEqual(limited["empirical_band"], r["empirical_band"])
        self.assertEqual(limited["scenario"]["forecast"], [0, 0])

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_graph_and_corrupted_trace(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            req = Request(
                capabilities=["forecast", "capacity_plan"],
                inputs=dict(inputs(), capacity=2),
            )
            r = execute(req)
            self.assertEqual(r["execution"]["models_loaded"], 0)
            self.assertEqual(r["result"]["capacity_plan"]["exceeded_steps"], [1])
            f = r["result"]["forecast"]
            self.assertEqual(f["method"], "seasonal_naive")
            self.assertEqual(f["empirical_band"], [[3, 3], [1, 1]])
            f["selection"]["origins"][1] += 1
            with self.assertRaises(PoolError):
                validate_selection(req.inputs, f)
