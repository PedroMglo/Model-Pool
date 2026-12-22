"""Bounded text groups share a load, without sharing state across requests."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import contracts, validate
from model_pool_mcp.planner import eligible_intents
from model_pool_mcp.service import execute, preview


def payload():
    return {
        "role": "passage",
        "dimension": 384,
        "pooling": "masked_mean_l2",
        "batch_sizes": [2, 1],
        "vectors": [[float(i == j) for j in range(384)] for i in range(3)],
    }


class EmbeddingBatches(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.req = Request(
            capabilities=["embed"],
            policy={"max_steps": 2},
            inputs={
                "embedding_batches": [["primeiro", "segundo"], ["terceiro"]],
                "embedding_role": "passage",
            },
        )

    def test_preview_discovers_alternative_and_charges_each_group(self):
        self.assertIn("embedding_batches", contracts()["embed"]["alternative_inputs"])
        self.assertIn("embed", eligible_intents(self.req).values())
        result = preview(self.req)
        self.assertEqual(result["planning"]["embedding_batch_sizes"], [2, 1])
        self.assertEqual(result["planning"]["cost_review"]["required_steps"], 2)
        self.assertEqual(result["planning"]["cost_review"]["remaining_steps"], 0)
        self.assertEqual(result["execution"]["models_loaded"], 0)

    def test_boundaries_and_shared_load(self):
        def step(cap, req, **kwargs):
            result = payload()
            self.assertEqual(
                req.inputs.embedding_batches, self.req.inputs.embedding_batches
            )
            validate(cap, result, req.inputs)
            return {
                "capability": cap,
                "result": result,
                "provenance": {"model": "fixture"},
            }

        with patch("model_pool_mcp.service._run_step", side_effect=step) as worker:
            results = [execute(self.req)]
            for instruction in ("Vetoriza os textos", "Embed the texts"):
                results.append(
                    ask(
                        AskRequest(
                            instruction=instruction,
                            inputs=self.req.inputs,
                            presentation="diagnostic",
                            policy=self.req.policy,
                        )
                    )
                )
            for result in results:
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["execution"]["steps_used"], 2)
                self.assertEqual(result["execution"]["models_loaded"], 1)
                self.assertEqual(
                    result["evidence"][0]["location"],
                    {"batch_sizes": [2, 1], "texts": 3},
                )
                self.assertEqual(result["result"], payload())
            self.assertEqual(worker.call_count, 3)

    def test_reject_oversized_conflicting_or_empty_inputs(self):
        for groups in (
            [[]],
            [[" "]],
            [["x"] * 17],
            [["x"]] * 5,
            [["a" * 12001]],
            [["a" * 12000] * 16, ["z"]],
        ):
            with self.assertRaises(ValueError):
                Inputs(embedding_batches=groups)
        for k, v in (
            ("text", "x"),
            ("texts", ["x"]),
            ("query", "q"),
            ("passages", ["x"]),
            ("entity_batches", [["z"]]),
            ("file_type", "txt"),
            ("code", "pass"),
        ):
            with self.assertRaises(ValueError):
                Inputs(embedding_batches=[["x"]], **{k: v})

    def test_budget_and_exclusion_stop_before_launch(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            self.req.policy.max_steps = 1
            for call in (preview, execute):
                self.assertEqual(call(self.req)["error"]["code"], "step_budget")
            self.req.policy.max_steps = 2
            self.req.policy.exclude = ["embed"]
            self.assertEqual(execute(self.req)["error"]["code"], "excluded")
            self.req.policy.exclude = []
            self.req.capabilities.append("count")
            self.assertIn(
                execute(self.req)["error"]["code"],
                ("missing_inputs", "unsupported_combination"),
            )
            worker.assert_not_called()

    def test_no_truncated_wrong_shape_or_spurious_groups(self):
        original = payload()
        for change in (
            {"batch_sizes": [1, 2]},
            {"batch_sizes": [2, True]},
            {"batch_sizes": [3]},
            {"vectors": original["vectors"][:2]},
            {"role": "query"},
        ):
            with self.assertRaises(PoolError):
                validate("embed", {**original, **change}, self.req.inputs)
        with self.assertRaises(PoolError):
            validate(
                "embed",
                original,
                Inputs(texts=["x", "y", "z"], embedding_role="passage"),
            )
        original.pop("batch_sizes")
        with self.assertRaises(PoolError):
            validate("embed", original, self.req.inputs)
