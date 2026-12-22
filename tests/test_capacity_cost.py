"""Known past windows and alert loss must agree across the public interfaces."""

import os
import tempfile
import unittest
from fractions import Fraction
from importlib.util import find_spec
from itertools import product
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.seasonal import ALERT_MEMBERS, cost_interval
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


@unittest.skipUnless(find_spec("numpy"), "optional seasonal methods")
class CapacityCost(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=home.name)
        env.start()
        self.addCleanup(env.stop)
        self.data = {
            "values": [
                5,
                7,
                12,
                9,
                2,
                9,
                12,
                0,
                9,
                8,
                3,
                7,
                11,
                11,
                7,
                12,
                2,
                9,
                7,
                5,
                3,
                5,
                3,
                4,
                12,
                9,
                11,
                9,
            ],
            "capacity": 10,
            "horizon": 2,
            "period": 4,
            "forecast_mode": "capacity_cost",
            "alert_costs": {"false_alarm": 1, "miss": 8},
        }

    def test_choice_and_reuse(self):
        for cap in ("forecast", "capacity_plan"):
            self.assertIn("capacity_cost", contracts()[cap]["forecast_mode"])
        req = Request(capabilities=["capacity_plan", "forecast"], inputs=self.data)
        plan = preview(req)
        self.assertEqual(plan["execution"]["steps"], [])
        self.assertEqual(
            plan["planning"]["alert_selection"]["costs"], self.data["alert_costs"]
        )
        out = execute(req)
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["execution"]["generative_calls"], 0)
        self.assertEqual(out["execution"]["steps"].count("forecast"), 1)
        result = out["result"]["forecast"]
        report = result["alert_selection"]
        self.assertEqual(report["origins"], [24, 20, 16, 12])
        self.assertEqual(report["observed_excesses"], 2)
        self.assertEqual(report["selected"], "phase_peak")
        self.assertEqual(result["weights"], {"level_transfer": 0.5, "analog": 0.5})
        self.assertEqual(report, out["result"]["capacity_plan"]["alert_selection"])
        self.assertEqual(report, out["operations"][0]["provenance"]["alert_selection"])
        self.assertEqual(
            out["evidence"][0]["location"]["validation_origins"], report["origins"]
        )
        for prompt in ("Previsão e folga de capacidade", "Forecast and headroom"):
            other = ask(
                AskRequest(
                    instruction=prompt, inputs=self.data, presentation="diagnostic"
                )
            )
            self.assertEqual(other["result"]["forecast"]["alert_selection"], report)

    def test_omissions_ties_and_scenarios(self):
        a = forecast({**self.data, "alert_costs": {"miss": 1, "false_alarm": 1}})
        self.assertEqual(a["method"], "seasonal_median")
        b = forecast(self.data, omit=("analog",))
        self.assertNotIn("phase_peak", b["alert_selection"]["candidates"])
        self.assertEqual(b["method"], "level_transfer")
        self.assertEqual(
            forecast(self.data)["alert_selection"],
            forecast({**self.data, "scenario_bounds": [0, 1]})["alert_selection"],
        )
        equal = forecast({**self.data, "values": [10] * 32})
        self.assertEqual(equal["method"], "last")
        self.assertEqual(equal["alert_selection"]["observed_excesses"], 0)

    def test_price_intervals_include_exact_ties(self):
        names = ALERT_MEMBERS[:3]
        errors = dict.fromkeys(names, 0)
        ratios = sorted({Fraction(a, b) for a, b in product(range(1, 6), repeat=2)})
        for counts in product(range(3), repeat=6):
            scores = {
                name: {
                    "false_alarms": counts[2 * i],
                    "misses": counts[2 * i + 1],
                    "peak_mae": int(i == 0),
                }
                for i, name in enumerate(names)
            }
            winners = [
                min(
                    names,
                    key=lambda k: (
                        scores[k]["false_alarms"] * r.denominator
                        + scores[k]["misses"] * r.numerator,
                        scores[k]["peak_mae"],
                    ),
                )
                for r in ratios
            ]
            for name in set(winners):
                limits = cost_interval(scores, errors, name)
                low = Fraction(limits["lower"])
                high = Fraction(limits["upper"]) if limits["upper"] else None
                self.assertEqual(
                    [w == name for w in winners],
                    [
                        (r > low or (limits["include_lower"] and r == low))
                        and (
                            high is None
                            or r < high
                            or (limits["include_upper"] and r == high)
                        )
                        for r in ratios
                    ],
                )

    def test_uninformative_costs(self):
        data = {**self.data, "values": [10] * 32}
        result = forecast(data)
        limits = result["alert_selection"]["miss_to_false_alarm_interval"]
        self.assertEqual(
            limits,
            {
                "lower": "0",
                "upper": None,
                "include_lower": False,
                "include_upper": False,
            },
        )
        limits["upper"] = "1"
        with self.assertRaises(PoolError):
            validate("forecast", result, Inputs(**data))

    def test_invalid_claims_and_unsupported_risk(self):
        for bad in (
            None,
            {},
            {"miss": True, "false_alarm": 1},
            {"miss": 0, "false_alarm": 1},
            {"miss": 1, "false_alarm": 1.5},
        ):
            with self.assertRaises(ValueError):
                Inputs(**{**self.data, "alert_costs": bad})
        for change in ({"capacity": None}, {"forecast_mode": "rolling"}):
            with self.assertRaises(ValueError):
                Inputs(**{**self.data, **change})
        for caps, policy in [
            (["stats"], {}),
            (["capacity_plan"], {"risk": "critical"}),
        ]:
            self.assertNotEqual(
                preview(Request(capabilities=caps, inputs=self.data, policy=policy))[
                    "status"
                ],
                "preview",
            )
        result = forecast(self.data)
        validate("forecast", result, Inputs(**self.data))
        result["alert_selection"]["candidates"]["analog"]["loss"] = -1
        with self.assertRaises(PoolError):
            validate("forecast", result, Inputs(**self.data))


class MeterAnswers(unittest.TestCase):
    def answer(self, goal, data, pt=True):
        from model_pool_mcp.presentation import render

        return render(goal, data, lambda a, b: a if pt else b, None, rank_fusion=None)

    def test_capacity_labels_separate_band_from_point(self):
        plan = {
            "column": None,
            "capacity": 100,
            "headroom": [1, 0, -1],
            "exceeded_steps": [3],
            "possible_excess_steps": [2, 3],
        }
        pt = self.answer("capacity_plan", plan)
        self.assertIn("Folga prevista 1, 0, -1", pt)
        self.assertIn("excesso previsto — 3", pt)
        self.assertIn("banda empírica — 2, 3", pt)
        self.assertNotIn("None", pt)
        self.assertNotIn("Alerta", pt)
        en = self.answer(
            "capacity_plan", {**plan, "scenario": {"headroom": [1, 2, 3]}}, False
        )
        self.assertIn("Unverified scenario headroom 1, 2, 3", en)
        self.assertIn("Projected excess at steps — 3", en)

    def test_alert_is_not_derived_from_projected_excess(self):
        plan = {
            "capacity": 100,
            "headroom": [0],
            "exceeded_steps": [],
            "possible_excess_steps": [],
            "alert_selection": {"alert": True, "selected": "observed"},
        }
        text = self.answer("capacity_plan", plan, False)
        self.assertTrue(text.startswith("Alert · observed"))
        self.assertIn("Experimental", text)
        self.assertIn("steps — none", text)

    def test_posterior_reports_credible_interval(self):
        data = {"interval_95": [0.1, 0.9], "alpha": 2, "beta": 2, "mean": 0.5}
        for pt, prefix in [
            (True, "Intervalo de credibilidade de 95%"),
            (False, "95% credible interval"),
        ]:
            text = self.answer("posterior", data, pt)
            self.assertIn(prefix + " [0.1, 0.9]", text)
            self.assertIn("Beta(2, 2)", text)

    def test_anomaly_position_conventions(self):
        native = self.answer("anomalies", {"anomalies": [{"record": 1, "value": 19}]})
        self.assertIn("a partir de 1", native)
        self.assertIn("(1, 19)", native)
        temporal = self.answer("anomalies", {"anomalies": [0], "scores": [-1]}, False)
        self.assertIn("zero-based", temporal)
        self.assertTrue(temporal.endswith("— 0"))
        self.assertEqual(
            self.answer("anomalies", {"anomalies": []}), "Nenhuma anomalia assinalada."
        )
