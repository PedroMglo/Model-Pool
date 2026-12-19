import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from model_pool_mcp.compute.dashboard import render
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.reports import report
from scripts.lease_offline_study import (
    SCENARIOS,
    Arrival,
    evaluate,
    predict,
    study,
)
from scripts.lease_replay import replay


class CausalLeaseStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = study()

    def run_for(self, scenario, mode="automatic"):
        return self.study["cases"][scenario]["runs"][mode]

    def test_perfect_forecast_regression(self):
        self.assertEqual(replay(batch=False, max_idle_ms=0)["allocated_ms"], 34_000)
        self.assertEqual(replay(batch=True, max_idle_ms=0)["allocated_ms"], 28_000)
        self.assertEqual(replay(batch=True, max_idle_ms=5_000)["allocated_ms"], 23_500)

    def test_hidden_arrival_cannot_change_existing_decisions(self):
        first = Arrival(1, 0)
        early = evaluate(SCENARIOS[0], "automatic", (first, Arrival(2, 10_700)))
        late = evaluate(SCENARIOS[0], "automatic", (first, Arrival(2, 16_200)))
        self.assertEqual(early["decisions"][:2], late["decisions"][:2])
        self.assertEqual(early["decisions"][1]["mode"], "adaptive-warm")
        self.assertEqual(early["allocations"], 1)
        self.assertEqual(late["allocations"], 2)
        self.assertLess(early["forecast_errors"][0]["error_ms"], 0)
        self.assertGreater(late["forecast_errors"][0]["error_ms"], 0)
        self.assertEqual(late["unfulfilled_forecasts"], 1)

    def test_uncertainty_can_force_release_and_avoids_false_hold_cost(self):
        expected, reason = predict(
            (11_000,) * 12, (Arrival(1, 0), Arrival(2, 17_000)), 22_000, True
        )
        self.assertIsNone(expected)
        self.assertEqual(reason, "forecast-low-confidence")
        self.assertGreater(
            self.run_for("sparse", "adaptive-warm")["allocated_ms"],
            self.run_for("sparse", "batch")["allocated_ms"],
        )
        self.assertLess(
            self.run_for("periodic-high-error")["false_hold_idle_ms"],
            self.run_for("periodic-high-error", "adaptive-warm")["false_hold_idle_ms"],
        )
        cold = self.run_for("cold-start")
        self.assertEqual(
            next(row for row in cold["decisions"] if row["stage"] == "lease")[
                "forecast_reason"
            ],
            "forecast-no-history",
        )

    def test_known_policy_bounds_apply_across_scenarios(self):
        for scenario, case in self.study["cases"].items():
            for mode, result in case["runs"].items():
                with self.subTest(scenario=scenario, mode=mode):
                    self.assertFalse(any(result["policy_violations"].values()))
        for scenario in ("colab-no-idle", "kaggle-no-idle"):
            self.assertEqual(self.run_for(scenario)["idle_ms"], 0)
        for scenario in (
            "stale-entitlement",
            "unknown-quota",
            "unknown-price",
            "credit-already-reserved",
        ):
            self.assertEqual(self.run_for(scenario)["allocations"], 0)
        blocked = self.run_for("unresolved-release")
        self.assertEqual(blocked["allocations"], 1)
        self.assertEqual(blocked["unresolved_allocations"], 1)
        self.assertEqual(blocked["allocated_ms"], 0)
        self.assertGreater(blocked["unresolved_reserved_microusd"], 0)

    def test_local_controls_and_capacity_are_scored_separately(self):
        self.assertEqual(
            self.run_for("classifier-control")["placements"], {"local/cpu": 24}
        )
        self.assertEqual(
            self.run_for("long-e5-active")["placements"], {"local/cuda": 24}
        )
        self.assertEqual(
            self.run_for("long-e5-suspended")["placements"], {"local/cpu": 24}
        )
        self.assertEqual(
            self.run_for("remote-only-vram", "local")["outcomes"], {"deferred": 24}
        )
        self.assertIsNone(
            self.run_for("remote-only-vram")["paired_comparisons"]["local"][
                "baseline_p95_ms"
            ]
        )
        self.assertIsNone(self.run_for("sustained-queue")["p95_ms"])
        self.assertEqual(self.run_for("mixed-successors")["outcomes"]["cancelled"], 4)
        capacity = self.study["simultaneous_capacity"]["selected"]
        self.assertEqual(capacity["light"]["resource"], "rtx")
        self.assertEqual(capacity["large"]["resource"], "t4")
        self.assertNotIn("overflow", capacity)

    def test_receipts_and_dashboard_use_the_same_synthetic_timeline(self):
        with TemporaryDirectory() as home:
            ledger = Ledger(Path(home))
            result = evaluate(SCENARIOS[0], "automatic", ledger=ledger)
            parameters = {"start": "2026-12-19", "end": "2026-12-20"}
            data = report(ledger, parameters)
            (remote,) = data["resource_usage"]
            self.assertEqual(remote["source"], "synthetic")
            self.assertEqual(remote["attempts"], 24)
            self.assertEqual(remote["allocation_requests"], result["allocations"])
            self.assertAlmostEqual(
                remote["confirmed_allocated_accelerator_hours"] * 3_600_000,
                result["allocated_ms"],
            )
            frame = render(data, "routing", parameters)
            self.assertIn("device-suspended", frame)
            self.assertIn("forecast-benefit", frame)
