"""Independent, replayable contradictions for exact rational systems."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import independently_verify, replay_contradiction
from model_pool_mcp.service import execute

EMPTY = {"solution": "EmptySet", "consistent": False, "rational_values": None}
DATA = {"matrix": [[1, 1], [1, -1], [2, 0]], "values": [10, 4, 13]}
POLICY = {"risk": "critical", "include_intermediate": True}


class LinearProofs(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, MODEL_POOL_HOME=home))

    def test_exact_row_combination(self):
        for matrix, rhs, indices, weights in [
            (DATA["matrix"], DATA["values"], [0, 1, 2], ["1", "1", "-1"]),
            ([[0, 0]], [0.4], [0], ["5/2"]),
            (
                [[0, 2], [0, 4], [1, 1], [1, 0]],
                [3, 6, 2, 2],
                [0, 2, 3],
                ["1/3", "-2/3", "2/3"],
            ),
            ([[0.5], [1]], [1, 1], [0, 1], ["2", "-1"]),
            ([[1, 2, 3], [2, 4, 6]], [7, 11], [0, 1], ["2/3", "-1/3"]),
        ]:
            with self.subTest(matrix=matrix):
                details = {}
                data = Inputs(matrix=matrix, values=rhs)
                method = independently_verify("linear", EMPTY, data, details=details)
                self.assertEqual(method, "rational_contradiction")
                self.assertEqual(
                    details,
                    {
                        "proof_rows": indices,
                        "proof_multipliers": weights,
                        "proof_rhs": "1",
                    },
                )

    def test_reject_false_and_incomplete_empty_sets(self):
        for data in (
            Inputs(matrix=[[1], [2]], values=[2, 4]),
            Inputs(matrix=[[1, 1]], values=[2]),
        ):
            with self.assertRaises(PoolError):
                independently_verify("linear", EMPTY, data)
        for change in (
            {"consistent": 0},
            {"solution": "{}"},
            {"rational_values": []},
            {"rational_values": ["1"]},
        ):
            with self.assertRaises(PoolError):
                independently_verify("linear", EMPTY | change, Inputs(**DATA))

    def test_serialized_certificate_tampering(self):
        proof = {
            "proof_rows": [0, 1, 2],
            "proof_multipliers": ["1", "1", "-1"],
            "proof_rhs": "1",
        }
        for change in (
            {"proof_rows": [False, 1, 2]},
            {"proof_rows": [0, 1, 1]},
            {"proof_rows": [0, 2, 1]},
            {"proof_rows": [0, 1, 3]},
            {"proof_rhs": "0"},
            {"proof_multipliers": ["1", "1"]},
            *(
                {"proof_multipliers": ["1", "1", v]}
                for v in ("-2", "-1/0", "-2/2", 1, True, "-1" + "0" * 480)
            ),
            {"proof_multipliers": ["2", "2", "-2"]},
        ):
            with self.subTest(change=change), self.assertRaises(PoolError):
                replay_contradiction(proof | change, Inputs(**DATA))

    def test_cancellation(self):
        def stop():
            raise PoolError("cancelled", "Stop")

        with self.assertRaises(PoolError) as caught:
            independently_verify("linear", EMPTY, Inputs(**DATA), stop)
        self.assertEqual(caught.exception.code, "cancelled")

    def test_written_rank_changed_but_same_point(self):
        with patch(
            "model_pool_mcp.native.equations",
            return_value=(["x", "y"], [[1, 0], [0, 1]], [1, 1]),
        ):
            out = ask(
                AskRequest(
                    instruction="Solve: x+y=2, 2x+2y=4",
                    inputs={},
                    policy=POLICY,
                    presentation="diagnostic",
                )
            )
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "verification_conflict")
        self.assertFalse({"result", "evidence", "operations"} & out.keys())

    def test_written_contradiction_and_false_parse(self):
        request = AskRequest(
            instruction="Resolve: 0.5*x + 1 = 2; 2*x = 8",
            inputs={},
            policy=POLICY,
            presentation="diagnostic",
        )
        out = ask(request)
        self.assertEqual(out["status"], "ok", out)
        self.assertIs(out["result"]["verification"]["written_equations"], True)
        self.assertIn("não tem solução", out["answer"])
        with patch(
            "model_pool_mcp.native.equations",
            return_value=(["x"], [[0.5], [2]], [1, 10]),
        ):
            out = ask(request)
        self.assertEqual(out["error"]["code"], "verification_conflict")

    def test_math_language(self):
        from model_pool_mcp.decisions import decide

        for request, language in (
            ("Resolve: x=1; x=2", "pt"),
            ("Resolve o sistema linear: x=1; x=2", "pt"),
            ("Resolva a equação x=2", "pt"),
            ("Solve: e=3; e=2", "en"),
            ("Please solve the linear system: e=1; x=3", "en"),
        ):
            with self.subTest(request=request):
                self.assertEqual(decide(request, None, Inputs()).language, language)

    def test_trace_and_budget(self):
        q = Request(capabilities=["solve_linear"], inputs=DATA, policy=POLICY)
        preview = execute(q.model_copy(update={"preview": True}))
        self.assertEqual(preview["execution"]["steps_used"], 0)
        out = execute(q)
        self.assertEqual(out["status"], "ok")
        ex = out["execution"]
        self.assertEqual(ex["steps_used"], 2)
        self.assertEqual(ex["models_loaded"], 0)
        self.assertEqual(ex["generative_calls"], 0)
        self.assertEqual(ex["critical_checks"][0]["method"], "rational_contradiction")
        self.assertEqual(out["evidence"][1]["value"], out["result"]["verification"])
        self.assertEqual(out["evidence"][1]["depends_on"], ["e0"])
        self.assertEqual(out["result_evidence"], {"linear": ["e0", "e1"]})
        limited = Request(
            capabilities=["solve_linear"], inputs=DATA, policy=POLICY | {"max_steps": 1}
        )
        out = execute(limited)
        self.assertEqual(out["error"]["code"], "verification_budget")
        self.assertEqual(out["execution"]["steps_used"], 0)

    def test_damaged_proof_abstains_even_if_partial_allowed(self):
        q = Request(
            capabilities=["solve_linear"],
            inputs=DATA,
            policy=POLICY,
            allow_partial=True,
        )
        with patch(
            "model_pool_mcp.graph.linear_contradiction",
            return_value={
                "proof_rows": [2],
                "proof_multipliers": ["1"],
                "proof_rhs": "1",
            },
        ):
            result = execute(q)
        self.assertEqual(result["status"], "abstain")
        self.assertFalse({"result", "evidence", "operations"} & result.keys())
        self.assertEqual(result["error"]["code"], "verification_conflict")

    def test_infinite_solutions_remain_unverified(self):
        out = execute(
            Request(
                capabilities=["solve_linear"],
                inputs={"matrix": [[1, 1]], "values": [4]},
                policy=POLICY,
            )
        )
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "unverified")
        self.assertNotIn("result", out)
