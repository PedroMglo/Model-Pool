import json
import os
import tempfile
import unittest
from unittest.mock import patch

from test_rank_fusion import SCOPE, inputs

from model_pool_mcp.benchmark import benchmark
from model_pool_mcp.contracts import Request
from model_pool_mcp.service import execute, execution_slot, preview


class NativeFusion(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=folder,
                MODEL_POOL_QUEUE_MS="0",
                MODEL_POOL_WAIT_MS="0",
                MODEL_POOL_NATIVE_SLOT="1",
            )
        )
        self.request = Request(
            capabilities=["rerank"], inputs=inputs([2, 4, 0], [0, 1, 3])
        )

    def test_explicit_and_opt_in(self):
        with patch.dict(os.environ, MODEL_POOL_NATIVE_SLOT="0"):
            self.assertEqual(
                preview(self.request)["planning"]["execution_slot"], "shared"
            )
            reference = execute(self.request)
            with execution_slot():
                self.assertEqual(execute(self.request)["error"]["code"], "busy")
        self.assertEqual(preview(self.request)["planning"]["execution_slot"], "native")
        with execution_slot(), patch("model_pool_mcp.service._run_step") as worker:
            actual = execute(self.request)
            worker.assert_not_called()
        self.assertEqual(actual["result"], reference["result"])
        self.assertEqual(actual["execution"]["rss_scope"], "worker_tree_only")
        self.assertEqual(actual["execution"]["steps_used"], 1)
        self.assertEqual(actual["execution"]["models_loaded"], 0)
        with execution_slot(native=True):
            blocked = execute(self.request)
            self.assertEqual(blocked["error"]["code"], "busy")
            self.assertEqual(blocked["execution"]["steps_used"], 0)
            self.assertNotIn(SCOPE, json.dumps(blocked))

    def test_retrieval_cannot_use_native_lane(self):
        for mode in ("rerank", "cooperative", "dual_cosine"):
            request = Request(
                capabilities=["rerank"],
                inputs={
                    "query": "house",
                    "passages": ["red house", "oak"],
                    "retrieval_mode": mode,
                },
            )
            self.assertEqual(preview(request)["planning"]["execution_slot"], "shared")
            with execution_slot():
                self.assertEqual(execute(request)["error"]["code"], "busy")

    def test_respects_policy(self):
        for policy in ({"risk": "critical"}, {"exclude": ["rerank"]}):
            req = Request(
                capabilities=["rerank"], inputs=self.request.inputs, policy=policy
            )
            response = execute(req)
            self.assertIn(response["status"], ("abstain", "error"))
            self.assertEqual(response["execution"]["steps_used"], 0)
            self.assertNotIn(SCOPE, json.dumps(response))

    def test_local_benchmark_separates_sensor_scopes(self):
        data = benchmark(self.request, 3)
        self.assertNotIn(SCOPE, json.dumps(data))
        self.assertEqual(data["success_count"], 3)
        self.assertIsNone(data["max_worker_rss_mib"])
        self.assertIsNone(data["max_observed_worker_tree_kib"])
        self.assertGreater(data["caller_lifetime_peak_kib"], 0)
        ns = sorted(row["wall_ns"] for row in data["samples"])
        self.assertGreater(ns[0], 0)
        self.assertEqual((data["p50_wall_ns"], data["p95_wall_ns"]), tuple(ns[1:]))
        self.assertTrue(all(r["worker_tree_peak_kib"] is None for r in data["samples"]))
        self.assertNotIn("caller_lifetime_peak_kib", json.dumps(execute(self.request)))

    def test_worker_and_failure_cost(self):
        req = Request(
            capabilities=["inspect_python"],
            inputs={"code": "print('internal-example')"},
        )
        data = benchmark(req, 1)
        self.assertNotIn("internal-example", json.dumps(data))
        self.assertEqual(data["success_count"], 1)
        self.assertGreater(data["max_observed_worker_tree_kib"], 0)
        failed = {
            "status": "error",
            "error": {"code": "resource_budget"},
            "execution": {
                "peak_tree_rss_kib": 500,
                "models_loaded": None,
                "generative_calls": 0,
                "steps_used": 1,
            },
        }
        with patch("model_pool_mcp.benchmark.execute", return_value=failed):
            data = benchmark(req, 1)
        self.assertEqual(data["max_observed_worker_tree_kib"], 500)
        self.assertIsNone(data["p95_wall_ns"])
        self.assertIsNone(data["samples"][0]["models_loaded"])
        self.assertEqual(data["success_count"], 0)

    def test_abstention_and_invalid_runs(self):
        for bad in (0, -1, 31, True):
            with self.assertRaises(ValueError):
                benchmark(self.request, bad)
        data = benchmark(Request(capabilities=["rerank"], inputs=inputs([], [])), 1)
        self.assertEqual(data["status"], "error")
        self.assertEqual(data["success_count"], 0)
        self.assertEqual(data["samples"][0]["status"], "abstain")
        self.assertNotIn(SCOPE, json.dumps(data))
