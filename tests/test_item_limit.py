"""Cardinality-limited selection must carry a separate optimality proof."""

import unittest
from importlib.util import find_spec
from itertools import product
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import independently_verify, selection_optimum, validate
from model_pool_mcp.service import execute, preview


def brute(data):
    return max(
        sum(int(v) for v, b in zip(data.values, pick, strict=True) if b)
        for pick in product((False, True), repeat=len(data.values))
        if sum(pick) <= data.selection_max_items
        and sum(w for w, b in zip(data.weights, pick, strict=True) if b)
        <= data.capacity
    )


class ItemLimit(unittest.TestCase):
    def test_exact_answer_language_and_digits(self):
        for prompt, suffix in (
            ("Otimiza a seleção", "valor 1000009"),
            ("Optimize selection", "value 1000009"),
        ):
            out = ask(
                AskRequest(
                    instruction=prompt,
                    inputs={"values": [1000000, 9], "weights": [1, 1], "capacity": 2},
                    policy={"risk": "critical", "max_steps": 2},
                    presentation="diagnostic",
                )
            )
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(out["result"]["total_value"], 1000009)
            self.assertTrue(out["answer"].endswith(suffix), out["answer"])

    def test_malformed_proposals(self):
        data = Inputs(weights=[0, 1], values=[0, 1], capacity=1)
        for change in (
            {"selected": [True]},
            {"selected": [1, 1]},
            {"selected": [-1]},
            {"selected": None},
            {"selected": [2]},
            {"total_value": True},
            {"total_value": 1.1},
            {"total_value": "1"},
            {"total_value": None},
            {"total_value": 0, "selected": {}},
        ):
            result = {"selected": [1], "total_value": 1, "status": "OPTIMAL", **change}
            with self.assertRaises(PoolError):
                validate("optimize_selection", result, data)
            with self.assertRaises(PoolError):
                independently_verify("optimize", result, data)
        with self.assertRaises(PoolError):
            independently_verify(
                "optimize",
                {"status": "FEASIBLE", "selected": [1], "total_value": 1},
                data,
            )

    def test_boolean_and_string_inputs(self):
        for x in (True, "1"):
            for fields in ({"values": [x]}, {"weights": [x]}, {"capacity": x}):
                with self.assertRaises(ValueError):
                    Inputs(**fields)

    def test_strict_limit(self):
        for value in (True, "1", 1.0, -1, 0, 101):
            with self.assertRaises(ValueError):
                Inputs(selection_max_items=value)
        req = Request(
            capabilities=["stats"], inputs={"values": [1, 2], "selection_max_items": 1}
        )
        self.assertEqual(preview(req)["error"]["code"], "unsupported_combination")

    def test_enumerated(self):
        for weights in product((0, 2, 4), repeat=4):
            for limit, capacity in product((1, 2, 3, 4, 5), (0, 1, 3, 4, 5, 8)):
                data = Inputs(
                    weights=list(weights),
                    values=[0, 5, 2, 7],
                    capacity=capacity,
                    selection_max_items=limit,
                )
                self.assertEqual(
                    selection_optimum(data), brute(data), (weights, limit, capacity)
                )

    @unittest.skipUnless(find_spec("numpy"), "optional numeric backend")
    def test_large_proof_against_enumeration(self):
        data = Inputs(
            weights=[0, 300001, 300000, 24000, 30000, 800000],
            values=[1000000, 7, 9, 3, 2, 7],
            capacity=320000,
            selection_max_items=3,
        )
        self.assertEqual(selection_optimum(data), brute(data))
        self.assertEqual(selection_optimum(data), 1000009)

    def test_optional_limit_is_visible_and_applied(self):
        req = Request(
            capabilities=["optimize_selection"],
            inputs={
                "weights": [1, 1, 1, 2],
                "values": [4, 5, 6, 8],
                "capacity": 3,
                "selection_max_items": 2,
            },
            policy={"risk": "critical", "max_steps": 2},
        )
        self.assertEqual(preview(req)["planning"]["selection_max_items"], 2)
        out = execute(req)
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertEqual(out["result"]["selected"], [2, 3])
        self.assertEqual(out["result"]["selection_max_items"], 2)
        self.assertEqual(out["result"]["total_value"], 14)
        self.assertTrue(out["result"]["verification"]["verified"])
        self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_verify_both_limits(self):
        data = Inputs(
            weights=[1, 1, 2], values=[1, 1, 2], capacity=2, selection_max_items=1
        )
        result = {"selected": [2], "total_value": 2}
        self.assertEqual(independently_verify("optimize", result, data), "knapsack_dp")
        # Same optimal value and weight. Only the item limit detects the conflict.
        for change in ({"selected": [0, 1]}, {"selected": [1], "total_value": 1}):
            with self.assertRaises(PoolError) as err:
                independently_verify("optimize", {**result, **change}, data)
            self.assertEqual(err.exception.code, "verification_conflict")

    def test_cancel_and_preflight(self):
        data = Inputs(
            weights=[0, 1, 3], values=[2, 2, 3], capacity=1, selection_max_items=2
        )

        def cancel():
            raise PoolError("cancelled", "Stop")

        with self.assertRaisesRegex(PoolError, "Stop"):
            selection_optimum(data, check=cancel)
        req = Request(
            capabilities=["optimize_selection"],
            inputs={
                "weights": [999999, 1000000, 1],
                "values": [8, 9, 1],
                "capacity": 1000000,
                "selection_max_items": 2,
            },
            policy={"risk": "critical"},
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            for fn in (preview, execute):
                out = fn(req)
                self.assertEqual(out["error"]["code"], "verification_budget")
                self.assertFalse(out.get("result"))
            worker.assert_not_called()
