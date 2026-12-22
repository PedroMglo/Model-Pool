import itertools
import json
import os
import random
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import (
    AskRequest,
    Inputs,
    PoolError,
    RankFusion,
    Request,
    UnanimityCheck,
)
from model_pool_mcp.daily import dispatch
from model_pool_mcp.rank_bound import assess, validate_bound
from model_pool_mcp.rank_fusion import combine
from model_pool_mcp.service import execute

SCOPE = "3" * 64


def lst(indices):
    return {"scope": SCOPE, "positions": list(indices)}


def spec(groups, size=50, limit=8):
    return {
        "size": size,
        "limit": limit,
        "lists": [lst(range(len(groups)))],
        "unanimity_groups": groups,
    }


def payload(data):
    return {"retrieval_mode": "rank_fusion", "rank_fusion": data}


class Bound(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_scoped_shape(self):
        data = spec([1, 2])
        for bad in (
            {"reserve": True},
            {"reserve": 0},
            {"lists": []},
            {"lists": [lst([1, 2]), lst([])]},
            {"lists": [lst([2, 2])]},
            {"lists": [lst([0, 50])]},
            {"unanimity_groups": [1]},
            {"unanimity_groups": [0, True]},
            {"unanimity_groups": [0, "a"]},
            {"unanimity_groups": [0, 16]},
            {"unanimity_groups": None},
            {"unanimity_groups": [0, -1]},
            {"limit": 0},
        ):
            with self.assertRaises(ValueError):
                Inputs(**payload({**data, **bad}))
        with self.assertRaises(ValueError):
            Inputs(**payload(data), query="private")
        with self.assertRaises(ValueError):
            RankFusion.model_validate(data)
        with self.assertRaises(ValueError):
            Inputs(**payload(spec(list(range(17)))))

    def test_transport(self):
        for groups, skip in ((list(range(16)), True), ([3] * 8, False), ([], False)):
            data = payload(spec(groups))
            req = Request(
                capabilities=["rerank"],
                inputs=data,
                policy={"max_steps": 1, "exclude": ["embed"]},
            )
            pre = execute(req.model_copy(update={"preview": True}))
            self.assertEqual(
                pre["planning"]["rank_fusion"]["method"], "unanimity_bound"
            )
            self.assertEqual(pre["execution"]["steps_used"], 0)
            self.assertNotIn(SCOPE, json.dumps(pre))
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            r = out["result"]
            self.assertIs(r["skip_second"], skip)
            self.assertNotIn("ranking", r)
            self.assertNotIn("unanimity_groups", json.dumps(out))
            self.assertEqual(r["scope"], SCOPE)
            ex = out["execution"]
            self.assertEqual(
                (ex["models_loaded"], ex["generative_calls"], ex["steps_used"]),
                (0, 0, 1),
            )
            (event,) = out["evidence"]
            self.assertEqual(out["result_evidence"], {"rerank": [event["id"]]})
            self.assertIs(event["provenance"]["skip_second"], skip)
            for prompt in ("Reordena as listas", "Rerank the lists"):
                response = dispatch(
                    AskRequest(
                        instruction=prompt, inputs=data, presentation="diagnostic"
                    )
                )
                self.assertEqual(response["result"], r)
                self.assertNotIn(SCOPE, response["answer"])
                self.assertTrue(response["answer"])

    def test_denials(self):
        data = payload(spec(list(range(10))))
        for goals, pol in (
            (["rerank"], {"risk": "critical"}),
            (["rerank", "count"], {}),
            (["rerank"], {"exclude": ["rerank"]}),
            (["semantic"], {}),
        ):
            out = execute(Request(capabilities=goals, policy=pol, inputs=data))
            self.assertNotEqual(out["status"], "ok")
            self.assertFalse(out.get("result"))
            self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_tied_rival_and_unseen_items(self):
        # The eighth vote can come from the second list at exactly the rival's
        # rank. Giving ties to the known list would wrongly reject this case.
        left = lst([8, 1, 2, 3, 4, 5, 6, 7])
        right = lst([0, 1, 2, 3, 4, 5, 6, 7])
        data = {**spec([0] + [1] * 7, 9), "lists": [left]}
        self.assertFalse(assess(UnanimityCheck(**data))["skip_second"])
        fused = combine(RankFusion(size=9, lists=[left, right]))
        self.assertEqual({i["index"] for i in fused["ranking"]}, set(range(8)))
        self.assertTrue(assess(UnanimityCheck(**spec([0] + [1] * 7, 8)))["skip_second"])
        self.assertTrue(assess(UnanimityCheck(**spec([], 7)))["skip_second"])

    def test_output_guard(self):
        check = UnanimityCheck(**spec(list(range(16))))
        r = assess(check)
        self.assertEqual(r["prefix_upper_bound"], 3)
        for key, value in (
            ("skip_second", 1),
            ("skip_second", False),
            ("scope", "0" * 64),
            ("ranking", []),
            ("prefix_upper_bound", 2),
            ("method", "rrf"),
        ):
            with self.assertRaises(PoolError):
                validate_bound(check, {**r, key: value})

    def test_exhaustive_small_catalogue(self):
        rankings = [
            lst(p) for k in range(5) for p in itertools.permutations(range(4), k)
        ]
        for left in rankings:
            orders = [
                [
                    r["index"]
                    for r in combine(
                        RankFusion(size=4, limit=4, lists=[left, right])
                    ).get("ranking", [])
                ]
                for right in rankings
            ]
            for labels in itertools.product(range(2), repeat=4):
                groups = [labels[i] for i in left["positions"]]
                spec_ = UnanimityCheck(
                    size=4, lists=[left], unanimity_groups=groups, limit=4
                )
                result = assess(spec_)
                validate_bound(spec_, result)
                for order in orders:
                    if order:
                        prefix = next(
                            (
                                i
                                for i, k in enumerate(order)
                                if labels[k] != labels[order[0]]
                            ),
                            len(order),
                        )
                        self.assertLessEqual(prefix, result["prefix_upper_bound"])

    def test_large_and_short_lists(self):
        rng = random.Random(8261)
        for _ in range(2000):
            n = rng.randint(1, 48)
            labels = rng.choices(range(rng.randint(1, 16)), k=n)
            left, right = [
                lst(rng.sample(range(n), rng.randint(0, min(n, 16)))) for _ in range(2)
            ]
            limit = rng.randint(1, 16)
            check = UnanimityCheck(
                size=n,
                limit=limit,
                lists=[left],
                unanimity_groups=[labels[k] for k in left["positions"]],
            )
            r = assess(check)
            validate_bound(check, r)
            if r["skip_second"]:
                fused = combine(RankFusion(size=n, limit=limit, lists=[left, right]))
                order = fused.get("ranking", [])
                self.assertTrue(
                    len(order) < limit
                    or len({labels[row["index"]] for row in order}) > 1
                )
