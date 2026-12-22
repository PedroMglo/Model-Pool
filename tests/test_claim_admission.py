"""Adaptive claims must pay only for work that still has a possible answer."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import Request
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import ProviderRefusal, execute, preview


def fake_worker(cap, req, **kwargs):
    if cap == "rerank":
        result = {"ranking": [{"index": 0}, {"index": 1}]}
    else:
        assert cap == "verify_claim"
        result = {
            "relation": "neutral",
            "scores": {"neutral": 0.8, "entailment": 0.1, "contradiction": 0.1},
        }
    return {"capability": cap, "result": result, "provenance": {"model": "fixture"}}


class ClaimAdmission(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=folder.name, XDG_RUNTIME_DIR=folder.name
        )
        env.start()
        self.addCleanup(env.stop)

    def request(self, budget, *, partial=True, shared=False, source=None):
        data = {"query": "when", "claim": "claim-marker"}
        if not source:
            data["passages"] = ["first-marker", "second-marker"]
        return Request(
            capabilities=(["rerank"] if shared else []) + ["verify_claim"],
            inputs=data,
            language="en",
            file_ref=source,
            policy={"max_steps": budget, "include_intermediate": True},
            allow_partial=partial,
        )

    def assert_closed(self, result, code, steps):
        self.assertEqual(result["error"]["code"], code)
        self.assertEqual(result["failure_trace"]["charged_steps"], steps)
        for key in ("operations", "result", "result_evidence", "evidence"):
            self.assertFalse(result.get(key))
        self.assertNotIn("-marker", str(result))

    def test_preview_and_execution_reject_one_step(self):
        for shared, partial in ((False, True), (False, False), (True, False)):
            q = self.request(1, partial=partial, shared=shared)
            self.assertIn(
                "step_budget", preview(q)["planning"]["cost_review"]["blockers"]
            )
            with patch("model_pool_mcp.service._run_step") as worker:
                self.assert_closed(execute(q), "step_budget", [])
                worker.assert_not_called()

    def test_empty_store_before_workers(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assert_closed(execute(self.request(3)), "model_unavailable", [])
            worker.assert_not_called()

    def test_policy_reaches_both_providers_before_launch(self):
        seen = []

        def resolve(cap, lang, *, policy):
            seen.append((cap, lang, policy.max_steps))
            if cap == "verify_claim":
                raise ProviderRefusal("model_excluded", "fixture")

        with (
            patch("model_pool_mcp.service.resolve", side_effect=resolve),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            self.assert_closed(execute(self.request(3)), "model_excluded", [])
            worker.assert_not_called()
        self.assertEqual(seen, [("rerank", "en", 3), ("verify_claim", "en", 3)])

    def test_long_text_requires_shortlist_before_rank(self):
        path = self.root / "sample.txt"
        path.write_text("source-marker\n" * 17)
        token = grant(path)["file_ref"]
        self.addCleanup(revoke, token)
        with (
            patch("model_pool_mcp.service.resolve"),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            self.assert_closed(
                execute(self.request(2, source=token)), "step_budget", []
            )
            worker.assert_not_called()

    def test_fresh_pdf_requires_extraction(self):
        path = self.root / "sample.pdf"
        path.write_bytes(b"%PDF-1.4\n%%EOF")
        token = grant(path)["file_ref"]
        self.addCleanup(revoke, token)
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assert_closed(
                execute(self.request(2, source=token)), "step_budget", []
            )
            worker.assert_not_called()

    @patch("model_pool_mcp.service.resolve")
    def test_conditional_review_is_charged_but_unfinished_work_is_private(
        self, _resolve
    ):
        with patch("model_pool_mcp.service._run_step", side_effect=fake_worker):
            self.assert_closed(
                execute(self.request(2)), "step_budget", ["rerank", "verify_claim"]
            )
            result = execute(self.request(3))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["result"]["reviewed_indices"], [0, 1])

    @patch("model_pool_mcp.service.resolve")
    def test_partial_keeps_only_independently_requested_ranking(self, _resolve):
        for budget in (1, 2, 3):
            with patch("model_pool_mcp.service._run_step", side_effect=fake_worker):
                result = execute(self.request(budget, shared=True))
            self.assertEqual(result["execution"]["steps_used"], budget)
            self.assertEqual(result["execution"]["steps"].count("rerank"), 1)
            if budget == 3:
                self.assertEqual(result["status"], "ok")
                self.assertEqual(set(result["result_evidence"]), {"verify", "rerank"})
            else:
                self.assertEqual(result["status"], "partial")
                self.assertEqual(
                    [x["capability"] for x in result["operations"]], ["rerank"]
                )
                self.assertEqual(result["result_evidence"], {"rerank": ["e0"]})
                self.assertEqual(len(result["evidence"]), 1)
                self.assertNotIn("claim-marker", str(result))
                self.assertNotIn("relation", result["result"])
