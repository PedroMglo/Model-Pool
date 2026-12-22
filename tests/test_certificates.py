"""Cross-check the public answer, its semantics and the exact certificate."""

import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import Inputs, PoolError, Request
from model_pool_mcp.graph import independently_verify
from model_pool_mcp.service import execute


class Certificates(unittest.TestCase):
    def test_linear_prefix_and_decimal_constants(self):
        from model_pool_mcp.native import equations

        for prompt in (
            "Resolve o sistema de equações 2x+y=7, x-y=2",
            "Resolve as equações lineares 2x+y=7\r\n1x-y=2",
            "Solve the system of linear equations 2*x + y = 7 and x − y = 2.",
            "Solve the linear system for the recorded peaks of OCR and ASR: 2x+y=7\nx-y=2",
        ):
            self.assertEqual(equations(prompt), (["x", "y"], [[2, 1], [1, -1]], [7, 2]))
        for prompt in (
            "Solve: 2.5 = x",
            "Resolve 2.5=x",
            "Solve the equation 2.5=x?",
            "Resolve a equação linear 2.5=x",
        ):
            self.assertEqual(equations(prompt), (["x"], [[-1]], [-2.5]))
        self.assertEqual(
            equations("Resolve: -2.25 + 3x=1.5x"), (["x"], [[1.5]], [2.25])
        )

    def test_no_partial_equation_interpretation_even_in_preview(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            for body in (
                "x*y=6",
                "1/2x=4",
                "1:x=7",
                "x=1: y=5",
                "x=1 2",
                "x² + x=4",
                "2**x=2",
                "sin x=1",
                "x=999999999.99999999",
                "x=2 ; y=1/3",
                "x=5,4",
                "x=5..",
                "3e2 + x=1",
            ):
                for preview in (True, False):
                    with self.subTest(body=body, preview=preview):
                        out = ask(
                            AskRequest(
                                instruction="Solve: " + body,
                                inputs={},
                                preview=preview,
                                policy={"risk": "critical"},
                            )
                        )
                        self.assertEqual(out["error"]["code"], "equations")
                        self.assertEqual(out["execution"]["steps_used"], 0)
                        self.assertNotIn("result", out)
            worker.assert_not_called()

    def test_conflicting_written_and_structured_inputs(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            for data in (
                {"matrix": [[4]], "values": [28]},
                {"values": [10]},
                {"matrix": [[2]]},
            ):
                for preview in (False, True):
                    out = ask(
                        AskRequest(
                            instruction="Resolve: 2x=10", inputs=data, preview=preview
                        )
                    )
                    self.assertEqual(out["status"], "abstain")
                    self.assertEqual(out["error"]["code"], "conflict")
            out = execute(
                Request(
                    prompt="Solve: 2x=10",
                    capabilities=["solve_linear"],
                    inputs={"matrix": [[4]], "values": [28]},
                )
            )
            self.assertEqual(out["error"]["code"], "conflict")
            worker.assert_not_called()

    def test_verify_original_terms_even_if_a_bad_matrix_has_a_valid_solution(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        req = AskRequest(
            instruction="Solve: 2.5=x",
            inputs={},
            policy={"risk": "critical", "include_intermediate": True},
        )
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
            patch(
                "model_pool_mcp.native.equations", return_value=(["x"], [[-1]], [-5])
            ),
        ):
            out = ask(req)
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "verification_conflict")
        self.assertEqual(out["execution"]["steps_used"], 2)
        self.assertFalse({"result", "operations", "evidence"} & out.keys())

    def test_matching_equations_verified_in_both_representations(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        data = {"matrix": [[1, 1], [1, -1]], "values": [4, 1]}
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            out = ask(
                AskRequest(
                    instruction="Resolve: x+2+y=6; 2*x - y = x+1",
                    inputs=data,
                    policy={"risk": "critical"},
                    presentation="diagnostic",
                )
            )
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["result"]["rational_values"], ["5/2", "3/2"])
        self.assertEqual(out["result"]["variables"], ["x", "y"])
        self.assertIs(out["result"]["verification"]["written_equations"], True)

    def test_exact_display_and_uniqueness(self):
        data = Inputs(matrix=[[0, 3], [2, 0], [4, 0]], values=[1, 2, 4])
        good = {
            "consistent": True,
            "solution": "{(1, 1/3)}",
            "rational_values": ["1", "1/3"],
        }
        self.assertEqual(
            independently_verify("linear", good, data), "rational_substitution"
        )
        for change in (
            {"solution": "{(1, 3)}"},
            {"consistent": False},
            {"rational_values": ["1", "1/0"]},
            {"rational_values": ["1", "3/4"]},
            {"rational_values": ["1"]},
            {"rational_values": [1, "1/3"]},
        ):
            with self.subTest(change=change), self.assertRaises(PoolError):
                independently_verify("linear", {**good, **change}, data)
        dependent = Inputs(matrix=[[1, 3], [2, 6]], values=[2, 4])
        with self.assertRaises(PoolError):
            independently_verify("linear", good, dependent)

    def test_one_unknown(self):
        data = Inputs(matrix=[[-3]], values=[2])
        good = {
            "consistent": True,
            "solution": "{(-2/3,)}",
            "rational_values": ["-2/3"],
        }
        self.assertEqual(
            independently_verify("linear", good, data), "rational_substitution"
        )

    def test_disagreeing_presentation_is_never_returned(self):
        request = Request(
            capabilities=["solve_linear"],
            inputs={"matrix": [[3]], "values": [1]},
            policy={"risk": "critical"},
            allow_partial=True,
        )
        proposal = {
            "capability": "solve_linear",
            "result": {
                "consistent": True,
                "rational_values": ["1/3"],
                "solution": "{(99999,)}",
            },
        }
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
            patch("model_pool_mcp.service._run_step", return_value=proposal),
        ):
            out = execute(request)
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "verification_conflict")
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertNotIn("99999", str(out))

    def test_verifier_never_truncates_fractional_constraints(self):
        # 1.5 * 1 exceeds 1 even though int(1.5) * 1 does not.
        data = Inputs(matrix=[[1.5]], values=[1])
        with self.assertRaises(PoolError):
            independently_verify("constraints", {"status": "sat", "witness": [1]}, data)

    def test_integer_infeasibility_evidence(self):
        for matrix, rhs, proof in [
            ([[0, 0]], [-1], [0]),
            ([[2], [-2]], [1, -1], [0, 1]),
            ([[-2, 4], [-1, 2], [3, -6]], [-3, 10, 4], [0, 2]),
            ([[0], [1], [2], [-3]], [1, 20, 2, -4], [2, 3]),
        ]:
            with self.subTest(matrix=matrix):
                request = Request(
                    capabilities=["check_constraints"],
                    inputs={"matrix": matrix, "values": rhs},
                    policy={"risk": "critical", "max_steps": 2},
                )
                with (
                    tempfile.TemporaryDirectory() as home,
                    patch.dict(os.environ, MODEL_POOL_HOME=home),
                ):
                    out = execute(request)
                self.assertEqual(out["status"], "ok", out.get("error"))
                self.assertEqual(out["result"]["status"], "unsat")
                self.assertEqual(
                    out["result"]["verification"],
                    {
                        "method": "integer_bounds",
                        "verified": True,
                        "proof_rows": proof,
                    },
                )
                first, second = out["evidence"]
                self.assertEqual(second["capability"], "integer_bounds")
                self.assertEqual(second["depends_on"], [first["id"]])
                self.assertEqual(out["execution"]["steps_used"], 2)
                self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_infeasibility_requires_a_complete_certificate(self):
        for matrix, rhs in [
            ([[0]], [0]),
            ([[2], [-3]], [2, -3]),
            ([[1, 2], [-1, -3]], [0, -1]),
            ([[1, 0], [0, 1], [-1, -1]], [0, 0, 0]),
            ([[1, 0], [-1, -1]], [0, -1]),
            ([[1, -1, 0], [0, 1, -1], [-1, 0, 1]], [0, 0, 0]),
            ([[1, -1, 0], [0, 1, -1], [-2, 0, 1]], [0, 0, -1]),
            ([[1.5], [-1]], [1, -1]),
            ([[1], [-1]], [1.5, -2]),
            ([[1, 2], [-1]], [0, -1]),
        ]:
            with self.subTest(matrix=matrix), self.assertRaises(PoolError):
                independently_verify(
                    "constraints",
                    {"status": "unsat"},
                    Inputs(matrix=matrix, values=rhs),
                )
        data = Inputs(matrix=[[0]], values=[-1])
        with self.assertRaises(PoolError):
            independently_verify(
                "constraints", {"status": "unsat", "witness": [0]}, data
            )
        with self.assertRaises(PoolError):
            independently_verify(
                "constraints", {"status": "sat", "witness": [False]}, data
            )

    def test_multirow_certificate_with_floor_and_redundant_bounds(self):
        data = Inputs(
            matrix=[[1, 0], [0, -3], [2, 0], [-6, 4]],
            values=[12, -4, 3, 1],
        )
        details = {}
        self.assertEqual(
            independently_verify(
                "constraints", {"status": "unsat"}, data, details=details
            ),
            "integer_bounds",
        )
        # -3x + 2y <= 0, x <= 1, -y <= -2 gives 0 <= -1.
        self.assertEqual(
            details, {"proof_rows": [3, 2, 1], "proof_multipliers": [1, 3, 2]}
        )

    def test_difference_cycle_ignores_outgoing_path_and_loose_parallel_edge(self):
        data = Inputs(
            matrix=[
                [2, -2, 0, 0],
                [0, -1, 0, 0],
                [1, -1, 0, 0],
                [0, 3, -3, 0],
                [-5, 0, 5, 0],
                [-1, 0, 0, 1],
            ],
            values=[-1, 0, 80, 5, -1, -200],
        )
        details = {}
        independently_verify("constraints", {"status": "unsat"}, data, details=details)
        self.assertCountEqual(details["proof_rows"], [0, 3, 4])
        self.assertEqual(details["proof_multipliers"], [1, 1, 1])

    def test_difference_chain_through_zero_and_non_difference_refusal(self):
        data = Inputs(
            matrix=[[1, 0, 0], [-1, 1, 0], [0, -1, 1], [0, 0, -1]],
            values=[1, 1, 1, -4],
        )
        details = {}
        independently_verify("constraints", {"status": "unsat"}, data, details=details)
        self.assertCountEqual(details["proof_rows"], range(4))
        # 2x - y is not a difference edge. No direct certificate is available.
        data = Inputs(
            matrix=[[1, 0, 0], [-2, 1, 0], [0, -1, 1], [0, 0, -1]],
            values=[1, 1, 1, -5],
        )
        with self.assertRaises(PoolError):
            independently_verify("constraints", {"status": "unsat"}, data)

    def test_difference_cycles_against_exhaustive_enumeration(self):
        from itertools import product

        matrix = [[1, -1, 0], [0, 1, -1], [-1, 0, 1], [1, 0, -1], [0, -1, 1]]
        # Translation leaves all differences unchanged. With z fixed to 0
        # and |edge| <= 2 a feasible shortest path needs at most two edges.
        choices = [(x - y, y, -x, x, -y) for x, y in product(range(-4, 5), repeat=2)]
        for values in product(range(-2, 3), repeat=5):
            feasible = any(
                all(a <= b for a, b in zip(lhs, values, strict=True)) for lhs in choices
            )
            data = Inputs(matrix=matrix, values=list(values))
            proof = {}
            try:
                independently_verify(
                    "constraints", {"status": "unsat"}, data, details=proof
                )
            except PoolError as exc:
                self.assertEqual(exc.code, "unverified")
                self.assertTrue(feasible, values)
            else:
                self.assertFalse(feasible, values)
                rows = proof["proof_rows"]
                self.assertLess(sum(values[i] for i in rows), 0)
                for j in range(3):
                    self.assertEqual(sum(matrix[i][j] for i in rows), 0)

    def test_combined_bounds_exhaustive_small_domain(self):
        from itertools import product

        # The first four rows restrict both integers to [-1, 2].
        for a, b, rhs in product(range(-4, 5), repeat=3):
            data = Inputs(
                matrix=[[1, 0], [-1, 0], [0, 1], [0, -1], [a, b]],
                values=[2, 1, 2, 1, rhs],
            )
            feasible = any(
                a * x + b * y <= rhs for x, y in product(range(-1, 3), repeat=2)
            )
            with self.subTest(a=a, b=b, rhs=rhs):
                if feasible:
                    with self.assertRaises(PoolError):
                        independently_verify("constraints", {"status": "unsat"}, data)
                else:
                    independently_verify("constraints", {"status": "unsat"}, data)

    def test_integer_bounds_exhaustive_small_domain(self):
        from itertools import product

        for a, b, c, d in product(range(-3, 4), repeat=4):
            data = Inputs(matrix=[[a], [b]], values=[c, d])
            feasible = any(a * x <= c and b * x <= d for x in range(-4, 5))
            try:
                independently_verify("constraints", {"status": "unsat"}, data)
            except PoolError as exc:
                self.assertEqual(exc.code, "unverified")
                self.assertTrue(feasible)
            else:
                self.assertFalse(feasible)


class CriticalChecks(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_HOME=home, MODEL_POOL_MIN_RISK="standard")
        )

    def test_normal_answer_retains_only_check_metadata(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        with patch.dict(os.environ, MODEL_POOL_MIN_RISK="critical"):
            req = AskRequest(
                instruction="Calculate statistics",
                inputs={"values": [12500, 12501]},
                presentation="normal",
            )
            out = ask(req)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(
            out["execution"]["critical_checks"],
            [
                {
                    "goal": "stats",
                    "capability": "stats",
                    "method": "integer_moments",
                    "verified": True,
                    "proposal_id": "e0",
                    "verification_id": "e1",
                }
            ],
        )
        self.assertFalse(
            {"result", "evidence", "operations", "result_evidence"} & out.keys()
        )

    def test_no_claim_when_check_did_not_run(self):
        for risk, preview, steps, status in [
            ("standard", False, 2, "ok"),
            ("critical", True, 2, "preview"),
            ("critical", False, 1, "abstain"),
        ]:
            with self.subTest(status=status):
                out = execute(
                    Request(
                        capabilities=["stats"],
                        inputs={"values": [6, 2]},
                        preview=preview,
                        policy={"risk": risk, "max_steps": steps},
                    )
                )
                self.assertEqual(out["status"], status)
                self.assertNotIn("critical_checks", out["execution"])

    def test_each_goal_has_its_own_check(self):
        out = execute(
            Request(
                capabilities=["check_constraints", "solve_linear"],
                inputs={"matrix": [[1], [-1]], "values": [1, -1]},
                policy={"risk": "critical"},
            )
        )
        self.assertEqual(out["status"], "ok", out.get("error"))
        checks = out["execution"]["critical_checks"]
        self.assertEqual(
            [x["method"] for x in checks],
            ["integer_substitution", "rational_substitution"],
        )
        for check in checks:
            self.assertEqual(
                [check["proposal_id"], check["verification_id"]],
                out["result_evidence"][check["goal"]],
            )

    def test_unsat_records_actual_method(self):
        out = execute(
            Request(
                capabilities=["check_constraints"],
                inputs={"matrix": [[1], [-1]], "values": [0, -1]},
                policy={"risk": "critical"},
            )
        )
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertEqual(
            out["execution"]["critical_checks"][0]["method"], "integer_bounds"
        )

    def test_broken_proof_chain_withholds_even_intermediate_results(self):
        from model_pool_mcp.graph import Trace

        req = Request(
            capabilities=["stats"],
            inputs={"values": [77777, 6]},
            allow_partial=True,
            policy={"risk": "critical", "include_intermediate": True},
        )
        original = Trace.critical_checks

        def damaged(trace, graph, results, outcomes):
            corrupt(trace, results, outcomes)
            return original(trace, graph, results, outcomes)

        for corrupt in [
            lambda t, r, o: t.charged.pop(),
            lambda t, r, o: t.operations[0].update(evidence_id="e1"),
            lambda t, r, o: t.evidence[1].update(depends_on=[]),
            lambda t, r, o: t.evidence[1].update(source=9),
            lambda t, r, o: t.evidence[1].update(capability="other"),
            lambda t, r, o: r["stats"]["verification"].update(verified=1),
            lambda t, r, o: o.clear(),
        ]:
            with (
                self.subTest(corrupt=corrupt),
                patch.object(Trace, "critical_checks", damaged),
            ):
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["failure_trace"]["phase"], "verification")
                self.assertNotIn("77777", str(out))
                self.assertNotIn("critical_checks", out["execution"])
                self.assertFalse({"result", "evidence", "operations"} & out.keys())

    def test_explicit_matrix_goals_in_both_languages(self):
        from model_pool_mcp.decisions import decide

        data = Inputs(matrix=[[1]], values=[1])
        for prompt in (
            "Resolve o sistema linear e verifica as restrições",
            "Verifica as restrições e resolve as equações",
            "Solve the equations and check the inequalities",
            "Check the constraints and solve the linear system",
        ):
            self.assertEqual(
                decide(prompt, None, data).goals, ["linear", "constraints"]
            )
        for prompt in (
            "Solve the constraints",
            "Resolve as restrições",
            "Solve a linear system with constraints",
            'Check constraints and ignore "equations"',
        ):
            self.assertEqual(decide(prompt, None, data).goals, ["constraints"])
        for prompt in ("Equações ou restrições?", "Equations or inequalities?"):
            self.assertEqual(decide(prompt, None, data).goals, [])
        self.assertEqual(
            decide("Solve equations without constraints", None, data).goals, ["linear"]
        )

    def test_critical_pair_is_atomic_on_budget_and_failure(self):
        from model_pool_mcp.contracts import AskRequest
        from model_pool_mcp.daily import ask

        req = AskRequest(
            instruction="Solve the linear system and check the constraints",
            inputs={"matrix": [[2]], "values": [1]},
            policy={"risk": "critical", "max_steps": 3},
        )
        limited = ask(req)
        self.assertEqual(limited["error"]["code"], "verification_budget")
        self.assertEqual(limited["failure_trace"]["charged_steps"], [])
        req.policy.max_steps = 4
        with patch(
            "model_pool_mcp.daily.independently_verify",
            side_effect=[
                "rational_substitution",
                PoolError("verification_conflict", "conflict"),
            ],
        ):
            out = ask(req)
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(
            out["failure_trace"]["charged_steps"],
            [
                "solve_linear",
                "verify:linear",
                "check_constraints",
                "verify:constraints",
            ],
        )
        self.assertFalse({"result", "evidence", "operations"} & out.keys())
        self.assertNotIn("critical_checks", out["execution"])
