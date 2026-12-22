"""The first recoverable issue owns its phase even when later work succeeds."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.graph import Trace


class TraceAudit(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=home.name)
        env.start()
        self.addCleanup(env.stop)
        self.data = {"text": "private-sentinel blue"}
        self.prompt = "Count words, classify and extract entities"

    def test_planning_before_independent_success(self):
        for prompt, code in (
            (self.prompt, "labels"),
            ("Conta as palavras e pesquisa literal", "query"),
        ):
            for req in (
                AskRequest(instruction=prompt, inputs=self.data),
                Request(prompt=prompt, inputs=self.data, allow_partial=True),
            ):
                with self.subTest(req=type(req), code=code):
                    out = dispatch(req)
                    self.assertEqual(out["status"], "partial")
                    trace = out["failure_trace"]
                    self.assertEqual(
                        (trace["phase"], trace["code"]), ("planning", code)
                    )
                    self.assertEqual(trace["charged_steps"], ["count"])
                    self.assertEqual(trace["worker_attempts"], 0)
                    self.assertNotIn("private-sentinel", json.dumps(trace))

    def test_later_budget_failure_does_not_replace_first_issue(self):
        out = dispatch(
            Request(
                prompt='Count words, classify text and find literal "blue"',
                inputs=self.data,
                allow_partial=True,
                policy={"max_steps": 1},
            )
        )
        self.assertEqual([e["code"] for e in out["errors"]], ["labels", "step_budget"])
        self.assertEqual(out["failure_trace"]["phase"], "planning")
        self.assertEqual(out["failure_trace"]["charged_steps"], ["literal"])

    def test_execution_without_planning_issue(self):
        out = dispatch(
            Request(
                capabilities=["count", "fields"],
                inputs=self.data,
                allow_partial=True,
                policy={"max_steps": 1},
            )
        )
        self.assertEqual(out["failure_trace"]["phase"], "execution")
        self.assertEqual(out["failure_trace"]["code"], "step_budget")

    def test_fatal_delivery_error_takes_precedence(self):
        validate = Trace.validate_delivery

        def corrupt(trace, *args):
            trace.evidence.clear()
            validate(trace, *args)

        with patch.object(Trace, "validate_delivery", corrupt):
            out = dispatch(
                Request(prompt=self.prompt, inputs=self.data, allow_partial=True)
            )
        self.assertEqual(out["failure_trace"]["phase"], "verification")
        self.assertEqual(out["failure_trace"]["code"], "invalid_evidence")
        self.assertNotIn("private-sentinel", json.dumps(out))
        self.assertNotIn("result", out)

    def test_ambiguous_request_keeps_local_reason(self):
        out = dispatch(Request(prompt="ajuda", inputs=self.data))
        self.assertEqual(out["error"]["code"], "ambiguous_request")
        self.assertEqual(out["failure_trace"]["code"], out["error"]["code"])
        self.assertEqual(out["errors"], [{"code": "ambiguous"}])
        self.assertEqual(out["failure_trace"]["charged_steps"], [])
