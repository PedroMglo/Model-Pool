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
    ReservedCheck,
)
from model_pool_mcp.daily import dispatch
from model_pool_mcp.rank_bound import check_reservations, validate_reservations
from model_pool_mcp.rank_fusion import combine

SCOPE = "d" * 64


def rankings(*lists):
    return [{"scope": SCOPE, "positions": list(l)} for l in lists]


def make(**kwargs):
    return {
        "size": 30,
        "total_lists": 3,
        "limit": 8,
        "reserve": True,
        "lists": rankings([13, 5], [5, 11]),
        "protected_groups": [0, 0, 0, 1],
        **kwargs,
    }


def inputs(**kwargs):
    return {"retrieval_mode": "rank_fusion", "rank_fusion": make(**kwargs)}


class Reserved(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_strict_scope(self):
        for invalid in (
            {"reserve": False},
            {"reserve": 1},
            {"total_lists": 2},
            {"total_lists": 9},
            {"protected_groups": [1, 1, 0, 2]},
            {"protected_groups": [0, 0, 0]},
            {"protected_groups": [0, 1, 1, True]},
            {"protected_groups": [16, 0, 0, 1]},
            {"lists": rankings([1, 1], [2, 3])},
            {"lists": rankings([1, 2, 3], [4])},
            {"lists": rankings([1, 2], [3, 30])},
            {"lists": [*rankings([1, 2]), {"scope": "e" * 64, "positions": [3, 4]}]},
            {"unanimity_groups": []},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Inputs(**inputs(**invalid))

    def test_first_and_second(self):
        for changes, stop, count, remaining in (
            ({"lists": rankings([1, 2]), "protected_groups": [4, 5]}, True, 2, 2),
            ({"lists": rankings([]), "protected_groups": []}, False, 0, 2),
            ({}, True, 3, 1),
            ({"protected_groups": [1] * 4}, False, 3, 1),
            ({"size": 7, "lists": rankings([]), "protected_groups": []}, True, 0, 2),
        ):
            data = inputs(**changes)
            req = Request(capabilities=["rerank"], inputs=data)
            dry = dispatch(req.model_copy(update={"preview": True}))
            self.assertEqual(
                dry["planning"]["rank_fusion"]["method"], "reserved_unanimity"
            )
            self.assertEqual(dry["execution"]["steps_used"], 0)
            out = dispatch(req)
            self.assertEqual(out["status"], "ok")
            result = out["result"]
            self.assertIs(result["skip_remaining"], stop)
            self.assertEqual(result["protected_count"], count)
            self.assertEqual(result["remaining"], remaining)
            self.assertNotIn("ranking", result)
            self.assertNotIn("protected_groups", json.dumps(out))
            self.assertEqual(out["execution"]["steps_used"], 1)
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertEqual(out["execution"]["generative_calls"], 0)
            (ev,) = out["evidence"]
            self.assertIs(ev["provenance"]["skip_remaining"], stop)
            self.assertEqual(out["result_evidence"], {"rerank": [ev["id"]]})
            for q in ("Rerank the lists", "Reordena as listas"):
                other = dispatch(
                    AskRequest(instruction=q, inputs=data, presentation="diagnostic")
                )
                self.assertEqual(other["result"], result)
                self.assertNotIn(SCOPE, other["answer"])

    def test_denials(self):
        for policy in (
            {"risk": "critical"},
            {"exclude": ["rerank"]},
            {"minimum_quality": "qualified"},
        ):
            r = dispatch(
                Request(capabilities=["rerank"], inputs=inputs(), policy=policy)
            )
            self.assertNotEqual(r["status"], "ok")
            self.assertFalse(r.get("result"))
            self.assertEqual(r["execution"]["steps_used"], 0)

    def test_malformed_certificate(self):
        check = ReservedCheck(**make())
        r = check_reservations(check)
        for k, v in (
            ("protected_count", 4),
            ("reason", None),
            ("remaining", True),
            ("skip_remaining", 1),
            ("scope", "0" * 64),
            ("ranking", []),
            ("quota", 3),
        ):
            with self.assertRaises(PoolError):
                validate_reservations(check, {**r, k: v})

    def test_no_discarded_unanimous_result(self):
        rng = random.Random(20261221)
        for total, limit in itertools.product(range(2, 17), range(2, 17)):
            if total > limit:
                continue
            for _ in range(10):
                n = rng.randrange(1, 33)
                labels = rng.choices(range(rng.randrange(1, 5)), k=n)
                rows = [
                    rng.sample(range(n), rng.randrange(min(n, 16) + 1))
                    for _ in range(total)
                ]
                full = combine(
                    RankFusion(size=n, limit=limit, reserve=True, lists=rankings(*rows))
                )
                chosen = {r["index"] for r in full.get("ranking", [])}
                q = limit // total
                k = rng.randrange(1, total)
                prefixes = [r[:q] for r in rows[:k]]
                expected = {i for r in prefixes for i in r}
                self.assertTrue(expected <= chosen)
                spec = ReservedCheck(
                    **make(
                        size=n,
                        limit=limit,
                        total_lists=total,
                        lists=rankings(*prefixes),
                        protected_groups=[labels[i] for r in prefixes for i in r],
                    )
                )
                result = check_reservations(spec)
                validate_reservations(spec, result)
                if len(chosen) == limit and len({labels[i] for i in chosen}) == 1:
                    self.assertFalse(result["skip_remaining"])
                self.assertEqual(
                    result["skip_remaining"],
                    n < limit or len({labels[i] for i in expected}) > 1,
                )
