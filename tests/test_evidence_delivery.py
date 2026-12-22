"""Broken internal evidence must never accompany an accepted result."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, PoolError, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.graph import Trace


class Delivery(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, MODEL_POOL_HOME=home.name)
        env.start()
        self.addCleanup(env.stop)

    def rejected(self, request, corrupt):
        check = Trace.validate_delivery

        def damaged(trace, graph, results, outcomes, count):
            corrupt(trace, outcomes)
            check(trace, graph, results, outcomes, count)

        with patch.object(Trace, "validate_delivery", damaged):
            response = dispatch(request)
        self.assertEqual(response["status"], "error", response)
        self.assertEqual(response["error"]["code"], "invalid_evidence")
        self.assertEqual(response["failure_trace"]["phase"], "verification")
        self.assertEqual(response["execution"]["models_loaded"], 0)
        self.assertGreater(response["execution"]["steps_used"], 0)
        for key in ("result", "operations", "evidence", "result_evidence"):
            self.assertNotIn(key, response)
        self.assertNotIn("private-input", json.dumps(response))

    def test_inconsistent_nodes(self):
        request = Request(capabilities=["count"], inputs={"text": "private-input"})
        for change in (
            lambda t, o: t.evidence.clear(),
            lambda t, o: t.evidence[1].update(id="e0"),
            lambda t, o: t.evidence[1].update(depends_on=["e77"]),
            lambda t, o: t.evidence[1]["depends_on"].clear(),
            lambda t, o: t.evidence[1].update(depends_on=["e1"]),
            lambda t, o: t.evidence[0].update(source=False),
            lambda t, o: t.evidence[1].update(source=1),
            lambda t, o: t.evidence[1].update(location={"sources": [0, 1]}),
            lambda t, o: t.evidence[1].update(provenance={}),
            lambda t, o: t.evidence[1].update(capability="forecast"),
            lambda t, o: t.operations[0].update(evidence_id="e0"),
            lambda t, o: t.operations.append(t.operations[0]),
            lambda t, o: o.clear(),
            lambda t, o: o.update(count=["e0"]),
            lambda t, o: o.update(count=["e1", "e1"]),
            lambda t, o: o.update(count=["e1", "missing"]),
        ):
            with self.subTest(change=change):
                self.rejected(request, change)

    def test_other_completed_task_is_not_proof(self):
        req = Request(
            capabilities=["count", "literal"],
            inputs={"text": "private-input", "query": "input"},
        )
        out = dispatch(req)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(
            out["result_evidence"]["count"][0], out["result_evidence"]["literal"][0]
        )
        self.rejected(req, lambda t, o: o.update(count=o["literal"]))

    def test_hidden_and_partial_answers(self):
        for style in ("normal", "diagnostic"):
            for prompt in (
                "Count words.",
                "Count words and find the literal expression.",
            ):
                req = AskRequest(
                    instruction=prompt,
                    presentation=style,
                    inputs={"text": "private-input"},
                )
                self.assertIn(dispatch(req)["status"], ("ok", "partial"))
                self.rejected(req, lambda t, o: o.update(count=[]))

    def test_alignment_requires_two_sources_and_embeddings(self):
        def build(right=1, second="embed"):
            t = Trace(Request(inputs={}).policy, None, float("inf"))
            a = t.record("text", {}, [], 0)
            b = t.record("text", {}, [], right)
            ids = []
            for cap, deps in [("embed", [a]), (second, [b]), ("align", ids)]:
                key = t.record(cap, {}, deps)
                t.operations.append({"capability": cap, "evidence_id": key})
                ids.append(key)
            return t, ids

        def validate(t, ids):
            t.validate_delivery(
                [{"id": "align", "capability": "align"}],
                {"align": {"alignments": [1]}},
                {"align": ids},
                2,
            )

        validate(*build())
        for t, ids in (build(0), build(second="count")):
            with self.assertRaises(PoolError):
                validate(t, ids)
        for change in (
            lambda t, ids: ids.pop(0),
            lambda t, ids: t.evidence[-1]["location"].update(sources=[False, True]),
            lambda t, ids: t.evidence[-1]["location"].update(sources=[1, 0]),
            lambda t, ids: t.operations.pop(0),
        ):
            t, ids = build()
            change(t, ids)
            with self.assertRaises(PoolError):
                validate(t, ids)
