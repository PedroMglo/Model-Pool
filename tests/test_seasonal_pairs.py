"""Bounded seasonal cooperation on the same prefixes for every rule."""

import os
import tempfile
import unittest
from importlib.util import find_spec
from random import Random
from unittest.mock import patch

from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.graph import validate
from model_pool_mcp.seasonal import MEMBERS
from model_pool_mcp.seasonal_pairs import choose, project
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


def inputs():
    return {
        "period": 4,
        "horizon": 2,
        "forecast_mode": "seasonal_pair",
        "values": [Random(37 * i).randrange(30) for i in range(72)],
    }


class SeasonalPairs(unittest.TestCase):
    def test_strict_wins_and_ties(self):
        names = ("last", "seasonal_naive")

        def select(losses):
            return choose(
                [{("last",): 2, ("seasonal_naive",): 3, names: x} for x in losses],
                names,
                True,
            )[0]

        self.assertEqual(select([0] * 6 + [3] * 6), ("last",))
        self.assertEqual(select([0] * 7 + [4] * 5), names)
        self.assertEqual(select([0] * 8 + [6] * 4), ("last",))
        self.assertEqual(select([0] * 8 + [7] * 4), ("last",))

    def test_prefix_replay_and_widths(self):
        x = inputs()
        result = forecast(x)
        errors = [[], []]
        for i, t in enumerate(result["selection"]["origins"]):
            y = x["values"]
            prior = forecast(dict(x, values=[1000] * (72 - t) + y[:t]))
            self.assertEqual(
                prior["selection"]["selected"], result["selection"]["prior_choices"][i]
            )
            for lead, v in enumerate(prior["forecast"]):
                errors[lead].append(abs(y[t + lead] - v))
        for i, x in enumerate(result["forecast"]):
            width = sorted(errors[i])[-2]
            self.assertEqual(result["empirical_band"][i], [x - width, x + width])

    def test_exact_fit_and_omissions(self):
        x = inputs()
        exact = forecast(dict(x, values=[1, 4, 3, 2] * 18))
        self.assertEqual(exact["selection"]["pairs"], {})
        self.assertEqual(exact["weights"], {"seasonal_naive": 1})
        for name in MEMBERS:
            result = forecast(x, omit=(name,))
            self.assertNotIn(name, result["weights"])
            self.assertTrue(
                all(
                    name not in pair.split("+") for pair in result["selection"]["pairs"]
                )
            )
        for omit in (MEMBERS, ("unknown",)):
            with self.assertRaises(PoolError):
                forecast(x, omit=omit)

    def test_cost_of_current_projection(self):
        for mode, size in (("seasonal_pair", 2), ("seasonal_single", 1)):
            with patch("model_pool_mcp.seasonal_pairs.project", wraps=project) as calls:
                result = forecast(dict(inputs(), forecast_mode=mode))
            self.assertEqual(len(result["weights"]), size)
            self.assertEqual(calls.call_count, 4 * 24 + size)
            self.assertEqual(
                [x.args[-1] for x in calls.call_args_list[-size:]],
                result["selection"]["selected"],
            )

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_rules_match_phase_batch(self):
        for period in (2, 4, 12, 16, 24, 32):
            rng = Random(period)
            x = {
                "values": [rng.uniform(-20, 20) for _ in range(period * 6)],
                "period": period,
                "horizon": min(30, period),
                "forecast_mode": "phase",
            }
            candidates = forecast(x, research=True)["candidates"]
            for name in MEMBERS:
                self.assertEqual(
                    project(x["values"], period, x["horizon"], name), candidates[name]
                )

    def test_tampering(self):
        req = Request(capabilities=["forecast"], inputs=inputs())
        for field in ("weights", "point", "origins", "pair", "prior"):
            result = forecast(inputs())
            trace = result["selection"]
            if field == "weights":
                result["weights"] = {"last": 1}
            elif field == "point":
                result["forecast"][0] += 1
            elif field == "origins":
                trace["origins"].reverse()
            elif field == "pair":
                trace["pairs"].popitem()
            else:
                trace["prior_choices"][0] = ["last", "last"]
            with self.assertRaises(PoolError):
                validate("forecast", result, req.inputs)

    def test_graph_and_gaps(self):
        x = inputs()
        x["forecast_history"] = [1, None, *x.pop("values")]
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            req = Request(
                capabilities=["forecast", "capacity_plan"], inputs=dict(x, capacity=15)
            )
            plan = preview(req)
            self.assertEqual(plan["planning"]["seasonal_selection"]["max_pairs"], 6)
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertEqual(out["result"]["capacity_plan"]["exceeded_steps"], [1])
            evidence = out["evidence"][0]
            self.assertEqual(evidence["location"]["discarded_prefix"], 2)
            self.assertEqual(
                evidence["location"]["validation_origins"], list(range(48, 72, 2))
            )
            self.assertEqual(
                sum(r["weight"] > 0 for r in evidence["provenance"]["participants"]), 2
            )
            x["forecast_history"][2] = None
            short = Request(capabilities=["forecast"], inputs=x)
            self.assertNotEqual(preview(short)["status"], "preview")
            self.assertFalse(execute(short)["execution"]["steps"])
