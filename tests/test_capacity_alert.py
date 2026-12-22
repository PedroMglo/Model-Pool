"""Audit disjoint history windows and the separation between costs and forecasts."""

import os
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp.alerts import RULES, brier_scores, offsets, price_conflict, signal
from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.service import execute, preview
from model_pool_mcp.statistics import forecast


def costs(price):
    return {"false_alarm": 1, "miss": price}


def sample():
    return {
        "values": [(i * 53) % 83 for i in range(840)],
        "capacity": 78,
        "period": 24,
        "horizon": 6,
        "forecast_mode": "capacity_alert",
        "alert_costs": costs(5),
        "alert_scenarios": [costs(1), costs(20)],
    }


class AlertRequest(unittest.TestCase):
    def test_bounds_and_ties(self):
        self.assertIn("capacity_alert", contracts()["capacity_plan"]["forecast_mode"])
        self.assertEqual(offsets(48, 6, 1), list(range(42, 48)))
        self.assertEqual(offsets(1024, 24, 1), list(range(896, 1024)))
        self.assertFalse(signal(1, 6, costs(5)))
        self.assertTrue(signal(1, 6, costs(6)))
        for args in ((45, 6, 1), (1024, 24, 5), (100, 4, 0), (100, 0, 1)):
            with self.assertRaises(PoolError):
                offsets(*args)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            Inputs(alert_selector="brier")
        for change in (
            {"alert_selector": "other"},
            {"capacity": None},
            {"alert_costs": None},
            {"alert_scenarios": [costs(5)]},
            {"alert_scenarios": [costs(i) for i in range(1, 5)]},
            {"alert_scenarios": [{"false_alarm": 2, "miss": 10}]},
            {"forecast_mode": "capacity_cost"},
            {"alert_scenarios": [costs(True)]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                Inputs(**{**sample(), **change})

    def test_scoring_uses_only_resolved_horizons(self):
        votes = dict.fromkeys(RULES, (1, 4))
        future = dict.fromkeys(RULES, (1, 1))
        for label in (None, True, False):
            scores = brier_scores([(votes, True), (votes, False), (future, label)])
            self.assertEqual(set(scores.values()), {5 / 16})
        low = {"costs": {"miss": 999998, "false_alarm": 999999}, "alert": True}
        high = {"costs": {"miss": 999999, "false_alarm": 1000000}, "alert": False}
        self.assertTrue(price_conflict([high, low]))
        self.assertFalse(price_conflict([high, {**low, "alert": False}]))


@unittest.skipUnless(find_spec("numpy"), "optional seasonal methods")
class Alerts(unittest.TestCase):
    def test_conflict_detected_and_price_independent_selection(self):
        data = {
            **sample(),
            "values": [
                int(v)
                for v in "449243775012260306224928989099142093438413243391857561810081126588"
            ],
            "period": 4,
            "horizon": 2,
            "capacity": 8,
        }
        original = forecast(data)
        self.assertTrue(original["alert_selection"]["price_conflict"])
        self.assertIn("Price conflict", original["limitations"][-1])
        self.assertEqual(original, forecast({**data, "alert_selector": "cost"}))
        data["alert_selector"] = "brier"
        data["alert_scenarios"].reverse()
        req = Request(inputs=data, capabilities=["forecast", "capacity_plan"])
        self.assertEqual(
            preview(req)["planning"]["alert_selection"]["validation"],
            "rolling_brier_v1",
        )
        res = execute(req)["result"]
        self.assertEqual(res["forecast"]["forecast"], original["forecast"])
        d = res["capacity_plan"]["alert_selection"]
        self.assertFalse(d["price_conflict"])
        chosen = min(RULES, key=d["brier_scores"].get)
        high, low = d["scenarios"]
        ordered = [low, d, high]
        self.assertEqual({v["selected"] for v in ordered}, {chosen})
        flags = [v["alert"] for v in ordered]
        self.assertEqual(flags, sorted(flags))
        for v in ordered:
            standalone = forecast(
                {**data, "alert_costs": v["costs"], "alert_scenarios": []}
            )
            single = standalone["alert_selection"]
            self.assertEqual(single["selected"], chosen)
            self.assertEqual(single["alert"], v["alert"])
            self.assertEqual(single["brier_scores"], d["brier_scores"])
        for q in ("Previsão e folga de capacidade", "Forecast and headroom"):
            out = ask(AskRequest(instruction=q, inputs=data, presentation="diagnostic"))
            self.assertEqual(out["result"]["capacity_plan"]["alert_selection"], d)

    def test_brier_claims(self):
        data = Inputs(**sample(), alert_selector="brier")
        original = forecast(data.model_dump())
        validate("forecast", original, data)
        for mutation in (
            lambda d: d.update(price_conflict=True),
            lambda d: d.update(strategy="rolling_origin_v1"),
            lambda d: d["brier_scores"].pop("point"),
            lambda d: d["brier_scores"].update(point=0.123456),
            lambda d: d["brier_scores"].update(residual=float("nan")),
            lambda d: d["scenarios"][0].update(selected="unknown"),
        ):
            out = deepcopy(original)
            mutation(out["alert_selection"])
            with self.assertRaises(PoolError):
                validate("forecast", out, data)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=folder.name, XDG_RUNTIME_DIR=folder.name
        )
        env.start()
        self.addCleanup(env.stop)

    def test_public_contract(self):
        req = Request(
            inputs=sample(),
            capabilities=["forecast", "capacity_plan"],
            policy={"max_steps": 2},
        )
        plan = preview(req)
        self.assertFalse(plan["execution"]["steps"])
        self.assertEqual(plan["planning"]["alert_selection"]["candidates"], list(RULES))
        out = execute(req)
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertEqual(out["execution"]["steps"], ["forecast", "capacity_plan"])
        self.assertEqual(
            out["execution"]["generative_calls"] + out["execution"]["models_loaded"], 0
        )
        plan = out["result"]["capacity_plan"]
        d = plan["alert_selection"]
        self.assertEqual(d, out["operations"][0]["provenance"]["alert_selection"])
        self.assertEqual(d, out["result"]["forecast"]["alert_selection"])
        self.assertEqual(
            out["evidence"][0]["location"]["validation_origins"], d["origins"]
        )
        self.assertEqual(d["origins"], list(range(168, 840, 6)))
        for q in ("Previsão e folga de capacidade", "Forecast and headroom"):
            other = ask(
                AskRequest(instruction=q, inputs=sample(), presentation="diagnostic")
            )
            self.assertEqual(other["result"]["capacity_plan"], plan)
        for policy in ({"max_steps": 1}, {"risk": "critical"}):
            denied = execute(
                Request(inputs=sample(), capabilities=req.capabilities, policy=policy)
            )
            self.assertFalse(denied.get("result"))
            self.assertFalse(denied["execution"]["steps"])

    def test_historical_votes_match_scalar_replay(self):
        data = sample()
        y = data["values"]
        expected = {k: [0, 0] for k in RULES}
        past = []
        for t in range(168, len(y), 6):
            # One forecast per past issue time. Withhold the entire future.
            a = forecast(
                {
                    "values": y[t - 168 : t],
                    "period": 24,
                    "horizon": 6,
                    "forecast_mode": "phase_peak",
                },
                research=True,
            )
            peak = max(a["forecast"])
            truth = max(y[t : t + 6]) > 78
            phase = [row for row in past if (t - row[0]) % 24 == 0]
            near = sorted(past, key=lambda r: (abs(r[1] - peak), -r[0]))[:28]

            def vote(rows, *, correct=False, current=peak):
                if len(rows) < 4:
                    return current > 78
                n = sum(
                    (actual - pred > 78 - current if correct else actual > 78)
                    for _, pred, actual in rows
                )
                return n * 6 > len(rows)

            issued = {
                "point": peak > 78,
                "band": max(b for _, b in a["empirical_band"]) > 78,
                "seasonal_naive": max(y[t - 24 : t - 18]) > 78,
                "phase_rate": vote(phase),
                "observed": vote(past),
                "phase_residual": vote(phase, correct=True),
                "residual": vote(past, correct=True),
                "neighbors": vote(near),
                **{k: max(seq) > 78 for k, seq in a["candidates"].items()},
            }
            for k, flag in issued.items():
                expected[k][0] += int(flag and not truth)
                expected[k][1] += int(not flag and truth)
            past.append((t, peak, max(y[t : t + 6])))
        result = forecast(data)
        for k, r in result["alert_selection"]["candidates"].items():
            self.assertEqual([r["false_alarms"], r["misses"]], expected[k])
        current = forecast(
            {
                "values": y[-168:],
                "period": 24,
                "horizon": 6,
                "forecast_mode": "phase_peak",
            }
        )
        self.assertEqual(current["forecast"], result["forecast"])
        self.assertEqual(current["empirical_band"], result["empirical_band"])

    def test_prices_share_forecasts_and_change_decision(self):
        data = sample()
        out = forecast(data)
        primary = out["alert_selection"]
        self.assertEqual({r["alert"] for r in primary["scenarios"]}, {True, False})
        for row in primary["scenarios"]:
            single = forecast(
                {**data, "alert_costs": row["costs"], "alert_scenarios": []}
            )
            for k, v in row.items():
                self.assertEqual(single["alert_selection"][k], v)
            self.assertEqual(out["forecast"], single["forecast"])
        self.assertEqual(
            forecast({**data, "scenario_bounds": [0, 1]})["alert_selection"], primary
        )

    def test_invalid_claims(self):
        data = Inputs(**sample())
        original = forecast(sample())
        validate("forecast", original, data)
        for mutation in (
            lambda d: d.update(alert=not d["alert"]),
            lambda d: d["origins"].pop(),
            lambda d: d["votes"]["residual"].__setitem__(1, 200),
            lambda d: d["scenarios"][0]["candidates"]["point"].update(loss=-1),
            lambda d: d["scenarios"].reverse(),
            lambda d: d["candidates"]["observed"].update(alert=1),
        ):
            out = deepcopy(original)
            mutation(out["alert_selection"])
            with self.assertRaises(PoolError):
                validate("forecast", out, data)

    def test_gaps_preserve_origin(self):
        data = sample()
        y = data.pop("values")
        for size in (3, 190, 192):
            data["forecast_history"] = [1, None, *y[-size:]]
            req = Request(inputs=data, capabilities=["forecast"])
            out = execute(req)
            if size < 192:
                self.assertFalse(out.get("result"))
                self.assertFalse(out["execution"]["steps"])
            else:
                self.assertEqual(
                    out["result"]["alert_selection"]["origins"], [168, 174, 180, 186]
                )
