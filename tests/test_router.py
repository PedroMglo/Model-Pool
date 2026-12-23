import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.router import ExecutionBudget, RequestEnvelope, Router


class SpecializedRouterTests(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"MODEL_POOL_HOME": home}))
        self.llm = Mock()
        self.router = Router(llm=self.llm)

    def test_explicit_capability_bypasses_semantic_matching_and_llm(self):
        request = Request(capabilities=["inspect_python"], inputs={"code": "pass"})
        with patch("model_pool_mcp.decisions.matches", side_effect=AssertionError):
            result = self.router.specialized(RequestEnvelope(specialized=request))
        self.assertEqual(result["planning"]["method"], "explicit")
        self.assertEqual(result["execution"]["steps"], ["inspect_python"])
        self.assertEqual(self.llm.mock_calls, [])

    def test_recognized_intent_uses_rules_and_unknown_abstains_without_llm(self):
        request = Request(prompt="inspect Python AST", inputs={"code": "pass"})
        result = self.router.specialized(RequestEnvelope(specialized=request))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["planning"]["method"], "rules")
        unknown = self.router.specialized(
            RequestEnvelope(specialized=request.model_copy(update={"prompt": "?"}))
        )
        self.assertNotEqual(unknown["status"], "ok")
        self.assertEqual(unknown["execution"]["generative_calls"], 0)
        self.assertEqual(self.llm.mock_calls, [])

    def test_parallel_rejected_before_touching_executors(self):
        executor = Mock()
        router = Router(executor=executor, llm=self.llm)
        with self.assertRaises(PoolError) as failure:
            router.specialized(RequestEnvelope(budget=ExecutionBudget(parallel=True)))
        self.assertEqual(failure.exception.code, "parallel_unavailable")
        executor.assert_not_called()
        self.assertEqual(self.llm.mock_calls, [])
