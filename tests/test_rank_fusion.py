import json
import os
import random
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, RankFusion, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.rank_fusion import combine, validate_fusion
from model_pool_mcp.service import execute

SCOPE = "9" * 64


def spec(*lists, size=20, limit=3, reserve=True):
    return {
        "size": size,
        "limit": limit,
        "reserve": reserve,
        "lists": [{"positions": v, "scope": SCOPE} for v in lists],
    }


def inputs(*lists, **kwargs):
    return {"retrieval_mode": "rank_fusion", "rank_fusion": spec(*lists, **kwargs)}


class Fusion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.args = inputs([1, 2, 4, 0], [7, 4, 3, 2])

    def test_strict_scope_and_bounds(self):
        mixed = spec([1], [2])
        mixed["lists"][1]["scope"] = "0" * 64
        for data in (
            mixed,
            spec([0, 0], [3]),
            spec([1], [-1]),
            spec([0], [20]),
            spec([True], [1]),
            spec(["1"], [2]),
            spec([1]),
            spec([1], [2], limit=1),
            spec(list(range(17)), []),
            spec(*([[]] * 17)),
            spec([0], [1], reserve=1),
        ):
            with self.assertRaises(ValueError):
                RankFusion.model_validate(data)
        for args in (
            {"retrieval_mode": "rank_fusion"},
            {"rank_fusion": self.args["rank_fusion"]},
            {**self.args, "passages": ["sensitive"]},
            {**self.args, "query": "sensitive"},
            {**self.args, "context_size": 1},
        ):
            with self.assertRaises(ValueError):
                Inputs(**args)

    def test_preview_zero_load_and_provenance(self):
        req = Request(
            capabilities=["rerank"],
            inputs=self.args,
            policy={"max_steps": 1, "exclude": ["embed"]},
        )
        preview = execute(req.model_copy(update={"preview": True}))
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(preview["planning"]["steps"], ["rerank"])
        self.assertEqual(preview["planning"]["rank_fusion"]["lists"], 2)
        self.assertNotIn(SCOPE, json.dumps(preview))
        out = execute(req)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["execution"]["steps_used"], 1)
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["execution"]["generative_calls"], 0)
        self.assertEqual([r["index"] for r in out["result"]["ranking"]], [4, 1, 7])
        self.assertEqual(
            out["result"]["ranking"][0]["ranks"], {"list_00": 3, "list_01": 2}
        )
        (event,) = out["evidence"]
        self.assertEqual(event["provenance"]["source"], "consumer")
        self.assertEqual(event["provenance"]["scope"], SCOPE)
        self.assertEqual(event["provenance"]["quota"], 1)
        self.assertEqual(out["result_evidence"], {"rerank": [event["id"]]})

    def test_pt_en_no_text(self):
        for prompt in ("Rerank the lists", "Reordena as listas"):
            result = dispatch(
                AskRequest(
                    instruction=prompt, inputs=self.args, presentation="diagnostic"
                )
            )
            self.assertEqual(result["status"], "ok")
            self.assertIn("4, 1, 7", result["answer"])
            self.assertNotIn(SCOPE, result["answer"])

    def test_empty_shortlists_and_single_survivor(self):
        for other in ([], [9, 4]):
            result = execute(Request(capabilities=["rerank"], inputs=inputs([], other)))
            self.assertEqual(result["status"], "ok" if other else "abstain")
            self.assertEqual(result["execution"]["models_loaded"], 0)
            if other:
                self.assertEqual(
                    [r["index"] for r in result["result"]["ranking"]], other
                )
                self.assertEqual(result["result"]["participants"], ["list_01"])
            else:
                self.assertFalse(result["result"])
                self.assertEqual(result["failure_trace"]["charged_steps"], ["rerank"])

    def test_deny_critical_and_mixed_goals(self):
        for caps, policy in (
            (["rerank"], {"risk": "critical"}),
            (["rerank", "count"], {}),
            (["semantic"], {}),
        ):
            out = execute(Request(capabilities=caps, inputs=self.args, policy=policy))
            self.assertNotEqual(out["status"], "ok")
            self.assertFalse(out.get("result"))
            self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_check_result_and_reserved_members(self):
        rng = random.Random(301)
        for count in range(2, 17):
            for protect in (False, True):
                data = RankFusion.model_validate(
                    spec(
                        *(rng.sample(range(48), 16) for _ in range(count)),
                        size=48,
                        limit=16,
                        reserve=protect,
                    )
                )
                result = combine(data)
                validate_fusion(data, result)
                self.assertEqual(len(result["ranking"]), 16)
                for key in (
                    "scope",
                    "participants",
                    "source",
                    "quota",
                    "skipped",
                    "method",
                ):
                    with self.assertRaises(PoolError):
                        validate_fusion(data, {**result, key: None})
                with self.assertRaises(PoolError):
                    validate_fusion(
                        data, {**result, "ranking": result["ranking"][::-1]}
                    )
                result["ranking"][0]["score"] = 0
                with self.assertRaises(PoolError):
                    validate_fusion(data, result)
