"""Independent premise/hypothesis pairs share one verifier and one failure boundary."""

import os
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import validate
from model_pool_mcp.service import discover, execute, preview

PAIR = {"evidence": "A private premise.", "claim": "A private hypothesis."}
DATA = {"claim_pairs": [PAIR, {"claim": PAIR["evidence"], "evidence": PAIR["claim"]}]}
RESULT = {
    "relations": [
        {
            "index": 0,
            "relation": "neutral",
            "scores": {"neutral": 0.8, "contradiction": 0.1, "entailment": 0.1},
        },
        {
            "index": 1,
            "relation": "entailment",
            "scores": {"neutral": 0.2, "contradiction": 0.1, "entailment": 0.7},
        },
    ]
}


def worker(cap, req, **kwargs):
    assert cap == "verify_claim"
    assert [x.model_dump() for x in req.inputs.claim_pairs] == DATA["claim_pairs"]
    return {
        "capability": cap,
        "result": deepcopy(RESULT),
        "provenance": {"model": "fixture"},
    }


class ClaimPairs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=folder.name, XDG_RUNTIME_DIR=folder.name
        )
        env.start()
        self.addCleanup(env.stop)

    def request(self, **policy):
        return Request(capabilities=["verify_claim"], inputs=DATA, policy=policy)

    def test_bounds_and_mixed_sources(self):
        for pairs in (
            [],
            [PAIR] * 65,
            [PAIR | {"claim": " "}],
            [{"claim": "x"}],
            [PAIR | {"evidence": "x" * 12001}],
            [PAIR | {"extra": "x"}],
            [PAIR | {"claim": "x" * 12000}] * 10,
        ):
            with self.subTest(n=len(pairs)), self.assertRaises(ValueError):
                Inputs(claim_pairs=pairs)
        for key, value in (
            ("claim", "c"),
            ("evidence", "p"),
            ("query", "q"),
            ("text", "x"),
            ("passages", ["a"]),
            ("evidence_mode", "contrast"),
            ("file_type", "txt"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Inputs(**DATA, **{key: value})
        self.assertEqual(len(Inputs(claim_pairs=[PAIR] * 64).claim_pairs), 64)

    def test_preview_prices_each_pair(self):
        self.assertIn("claim_pairs", discover()["contracts"]["verify_claim"])
        for n in (1, 2, 64):
            q = Request(
                capabilities=["verify_claim"],
                inputs={"claim_pairs": [PAIR] * n},
                policy={"max_steps": n},
            )
            p = preview(q)
            self.assertEqual(p["status"], "preview")
            self.assertEqual(p["planning"]["claim_pair_count"], n)
            self.assertEqual(p["planning"]["cost_review"]["required_steps"], n)
            self.assertEqual(p["execution"]["steps_used"], 0)
            self.assertNotIn("private", str(p))

    @patch("model_pool_mcp.service._run_step", side_effect=worker)
    def test_ordered_receipt_and_single_call(self, run):
        out = execute(self.request(max_steps=2, include_intermediate=True))
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["result"], RESULT)
        self.assertEqual(out["execution"]["steps_used"], 2)
        self.assertEqual(out["result_evidence"], {"verify": ["e0"]})
        self.assertEqual(out["evidence"][0]["location"], {"pair_indices": [0, 1]})
        self.assertNotIn("private", str(out))
        run.assert_called_once()

    @patch("model_pool_mcp.service._run_step", side_effect=worker)
    def test_ask_plural(self, run):
        for prompt in ("Verify these claims", "Verifica as afirmações"):
            out = ask(
                AskRequest(instruction=prompt, inputs=DATA, presentation="diagnostic")
            )
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"], RESULT)
            self.assertNotIn("private", str(out))
        self.assertEqual(run.call_count, 2)

    @patch("model_pool_mcp.service._run_step")
    def test_never_partially_started(self, run):
        for req, code in [
            (self.request(max_steps=1), "step_budget"),
            (self.request(exclude=["verify_claim"]), "excluded"),
            (self.request(risk="critical"), "independent_verification_unavailable"),
            (
                Request(inputs=DATA, capabilities=["count", "verify_claim"]),
                "unsupported_combination",
            ),
            (
                Request(
                    inputs=DATA,
                    capabilities=["verify_claim"],
                    prompt='Verify the claim "other"',
                ),
                "unsupported_combination",
            ),
        ]:
            req.allow_partial = True
            out = execute(req)
            self.assertEqual(out["error"]["code"], code)
            self.assertFalse(out.get("result"))
        run.assert_not_called()

    def test_malformed_predictions(self):
        data = Inputs(**DATA)
        validate("verify_claim", RESULT, data)
        a, b = RESULT["relations"]
        for rows in (
            [],
            [a],
            [b, a],
            [a, a],
            [a, b, b],
            [a | {"index": False}, b],
            [a | {"relation": "entailment"}, b],
            [a, b | {"scores": {"neutral": 1}}],
            [a | {"evidence": "echo"}, b],
        ):
            with self.assertRaises(PoolError):
                validate("verify_claim", {"relations": rows}, data)
        with self.assertRaises(PoolError):
            validate("verify_claim", RESULT, Inputs(**PAIR))

    @patch(
        "model_pool_mcp.service._run_step",
        side_effect=PoolError("token_limit", "too long"),
    )
    def test_failure_after_dispatch_returns_no_prefix(self, run):
        req = self.request()
        req.allow_partial = True
        out = execute(req)
        self.assertEqual(out["error"]["code"], "token_limit")
        self.assertFalse(out["result"])
        self.assertFalse(out["operations"])
        self.assertNotIn("private", str(out))
        run.assert_called_once()
