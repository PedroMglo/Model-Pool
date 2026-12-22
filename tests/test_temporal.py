import os
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp.contracts import Request
from model_pool_mcp.service import execute, preview


def series():
    # The injected value occurs frequently elsewhere. Only its timing is odd.
    rows = [[float(i % 8), float(i % 4)] for i in range(128)]
    rows[64][1] = 3.0
    return rows


@unittest.skipUnless(find_spec("numpy"), "requires the optional math extra")
class Temporal(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = patch.dict(os.environ, MODEL_POOL_HOME=temporary.name)
        home.start()
        self.addCleanup(home.stop)

    def test_constant_and_boundary(self):
        from model_pool_mcp.temporal import temporal_anomalies

        clean = temporal_anomalies([[1.0]] * 32)
        self.assertEqual(clean["anomalies"], [])
        self.assertTrue(all(x >= 0 for x in clean["scores"]))
        rows = series()
        rows[0][0] = 42
        rows[-1][0] = 42
        result = temporal_anomalies(rows)
        self.assertEqual(result["anomalies"], [0, 64, 127])
        self.assertEqual(result["channels"], [0, 1, 0])

    def test_translation_and_channel_scale(self):
        from model_pool_mcp.temporal import temporal_anomalies

        self.assertEqual(temporal_anomalies(series())["anomalies"], [64])
        result = temporal_anomalies([[10000 * u, v - 70] for u, v in series()])
        self.assertEqual(result["anomalies"], [64])

    def test_profile_and_provenance(self):
        req = Request(
            capabilities=["detect_anomalies"],
            inputs={"matrix": series(), "anomaly_mode": "temporal"},
        )
        plan = preview(req)
        self.assertEqual(plan["status"], "preview", plan)
        self.assertEqual(plan["planning"]["anomaly_mode"], "temporal")
        out = execute(req)
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["result"]["anomalies"], [64])
        self.assertEqual(
            out["operations"][0]["provenance"]["engine"], "bidirectional_analogs_v1"
        )
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["execution"]["generative_calls"], 0)

    def test_independent_windows_and_budget(self):
        windows = [series()[:32], series(), [[1.0]] * 65]
        inputs = {"anomaly_windows": windows, "anomaly_mode": "temporal"}
        request = Request(capabilities=["detect_anomalies"], inputs=inputs)
        plan = preview(request)["planning"]
        self.assertEqual(plan["window_sizes"], [32, 128, 65])
        self.assertEqual(plan["cost_review"]["required_steps"], 3)
        out = execute(request)
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertEqual(out["result"]["anomalies"], [96])
        self.assertEqual(out["execution"]["steps_used"], 3)
        self.assertEqual(out["evidence"][-1]["location"]["window_sizes"], [32, 128, 65])
        self.assertEqual(out["result"]["channels"], [1])
        with patch("model_pool_mcp.service._run_step") as worker:
            short = Request(
                capabilities=["detect_anomalies"],
                inputs=inputs,
                policy={"max_steps": 2},
            )
            self.assertEqual(execute(short)["error"]["code"], "step_budget")
            worker.assert_not_called()

    def test_window_shapes_and_conflicts(self):
        rows = series()
        for invalid in (
            {"anomaly_windows": [rows] * 17},
            {"anomaly_windows": [rows], "values": [1]},
            {"anomaly_windows": [rows], "matrix": rows},
            {"anomaly_windows": [rows[:9]]},
            {"anomaly_windows": [rows + [[1.0]]]},
            {"anomaly_windows": [[[1.0] * 32] * 1024] * 2},
        ):
            with self.assertRaises(ValueError):
                Request(capabilities=["detect_anomalies"], inputs=invalid)

    @unittest.skipUnless(find_spec("sklearn"), "requires sklearn")
    def test_no_fit_or_residual_crosses_windows(self):
        from model_pool_mcp.extended import builtins

        windows = [series(), series()[20:75], [[float(x)] for x in range(32)]]
        for mode in ("temporal", "retrospective"):
            batch = builtins(
                "detect_anomalies", {"anomaly_windows": windows, "anomaly_mode": mode}
            )
            expected = [
                v
                for matrix in windows
                for v in builtins(
                    "detect_anomalies", {"matrix": matrix, "anomaly_mode": mode}
                )["scores"]
            ]
            self.assertEqual(batch["scores"], expected)
            self.assertEqual(
                batch["anomalies"], [i for i, v in enumerate(expected) if v < 0]
            )

    def test_never_treat_temporal_as_online_or_univariate_tukey(self):
        for cap, values in (
            ("anomalies", {"values": [0] * 64, "anomaly_mode": "temporal"}),
            ("detect_anomalies", {"matrix": series()[:31], "anomaly_mode": "temporal"}),
            ("detect_anomalies", {"matrix": series(), "anomaly_mode": "latest"}),
        ):
            req = Request(capabilities=[cap], inputs=values)
            with (
                self.subTest(cap=cap),
                patch("model_pool_mcp.service._run_step") as worker,
            ):
                self.assertEqual(execute(req)["status"], "error")
                worker.assert_not_called()
