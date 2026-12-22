"""Selective field review must preserve the initial record links."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import Inputs, PoolError, Request
from model_pool_mcp.references import grant
from model_pool_mcp.service import execute, preview

PRIMARY = "e5-small"
PEER = "paraphrase-minilm"
MODE = {
    "alignment_mode": "record_review",
    "alignment_unit": "line",
    "alignment_records": {"size": 2, "minimum": 2},
}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for ctx in (
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=temp.name,
                XDG_RUNTIME_DIR=temp.name,
                MODEL_POOL_RESERVE_MIB="0",
                MODEL_POOL_MINILM_RESEARCH="1",
            ),
            patch("model_pool_mcp.service.available_mib", return_value=8192),
            patch(
                "model_pool_mcp.service.installed", return_value={"revision": "e" * 40}
            ),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)
        worker = patch("model_pool_mcp.service._run_step", side_effect=self.encode)
        self.worker = worker.start()
        self.addCleanup(worker.stop)

    def request(self, left="XabYcd", right="YdcXba", **policy):
        refs = []
        for i, rows in enumerate((left, right)):
            path = self.root / f"{i}.txt"
            path.write_text("\n".join(rows))
            refs.append(grant(path)["file_ref"])
        return Request(
            capabilities=["align"], file_refs=refs, inputs=MODE, policy=policy
        )

    @staticmethod
    def encode(cap, req, options, **kwargs):
        encoder = options["encoder"]
        texts = [*req.inputs.texts, *options["additional_passages"]]
        vectors = []
        for text in texts:
            if encoder == PRIMARY and text == "d":
                text = "c"
            vectors.append([int(text == k) for k in "XYabcd"])
        return {
            "capability": cap,
            "result": {"representation_id": encoder, "vectors": vectors},
        }

    def test_separate_proposals(self):
        req = self.request()
        plan = preview(req)["planning"]
        self.worker.assert_not_called()
        cost = plan["cost_review"]
        self.assertEqual(cost["required_steps"], 5)
        self.assertEqual(cost["alignment"]["conditional_steps"], 2)
        out = execute(req)
        self.assertEqual(out["status"], "ok", out.get("error"))
        result = out["result"]
        self.assertEqual(out["execution"]["steps_used"], 7)
        self.assertEqual(result["records"]["unmatched"], [1, 1])
        self.assertEqual([x["source"]["line"] for x in result["alignments"]], [1])
        self.assertEqual(
            result["records"]["links"],
            [
                {
                    "source_index": 0,
                    "target_index": 1,
                    "heading_lines": [1, 4],
                    "support": 2,
                    "line_pairs": [[2, 6], [3, 5]],
                }
            ],
        )
        self.assertEqual(
            result["review"],
            {
                "primary": PRIMARY,
                "peer": PEER,
                "reason": "reviewed",
                "proposed": 2,
                "initial": 1,
                "suggestions": [
                    {
                        "source_index": 1,
                        "target_index": 0,
                        "verified": False,
                        "heading_lines": [4, 1],
                        "support": 2,
                        "line_pairs": [[5, 3], [6, 2]],
                    }
                ],
            },
        )
        _a, z, *ops, final = out["evidence"]
        self.assertEqual(
            [e["location"]["lines"] for e in ops], [[1, 4]] * 2 + [[2, 3, 5, 6]] * 4
        )
        ids = [e["id"] for e in ops]
        self.assertEqual(final["depends_on"], ids)
        self.assertEqual(ops[-1]["depends_on"], [z["id"], *ids[:4]])

    def test_skip(self):
        for extra, reason in [
            ({"max_steps": 6}, "step_budget"),
            ({"exclude_models": [PEER]}, "model_excluded"),
        ]:
            out = execute(self.request(**extra))
            review = out["result"]["review"]
            self.assertEqual(review["reason"], reason)
            self.assertEqual(review["initial"], 1)
            self.assertFalse(review["suggestions"])
            self.assertEqual(out["execution"]["steps_used"], 5)
        out = execute(self.request("Xab", "Xba"))
        self.assertEqual(out["result"]["review"]["reason"], "all_anchored")
        self.assertEqual(self.worker.call_count, 12)

    def test_abstain_without_primary(self):
        for left, right, code, calls in [
            ("Ycd", "Ydc", "insufficient_alignment_support", 4),
            ("XabXcd", "XdcXba", "ambiguous_alignment", 2),
        ]:
            out = execute(self.request(left, right))
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["error"]["code"], code)
            self.assertFalse(out.get("result"))
            self.assertEqual(self.worker.call_count, calls)
            self.worker.reset_mock()

    def test_boundaries(self):
        for rows, reason in [
            ("XabY", "invalid_input"),
            ("Xa ", "invalid_input"),
            ("Xab" * 129, "passage_limit"),
        ]:
            req = self.request(rows, rows)
            self.assertIn(reason, preview(req)["planning"]["cost_review"]["blockers"])
            self.assertEqual(execute(req)["error"]["code"], reason)
        for policy in (
            {"max_steps": 4},
            {"risk": "critical"},
            {"minimum_quality": "qualified"},
            {"profile": "reproducible", "fingerprint": "0" * 64},
        ):
            self.assertNotEqual(execute(self.request(**policy))["status"], "ok")
        for change in ({"alignment_records": None}, {"alignment_unit": "passage"}):
            with self.assertRaises(ValueError):
                Inputs(**{**MODE, **change})
        self.worker.assert_not_called()

    def test_multiple_loads(self):
        rows = "Xab" * 65
        req = self.request(rows, rows)
        cost = preview(req)["planning"]["cost_review"]
        self.assertEqual(cost["required_steps"], 29)
        self.assertEqual(cost["alignment"]["conditional_steps"], 18)
        self.assertEqual(cost["alignment"]["loads_per_encoder"], [2, 2])
        self.assertEqual(cost["alignment"]["headings"]["loads_per_encoder"], [1, 1])
        team = cost["with_review"]
        self.assertEqual(team["steps"], 47)
        self.assertEqual(team["additional_steps"], 18)
        self.assertTrue(team["fits_steps"])
        self.worker.assert_not_called()

    def test_peer_failure_is_not_a_skip(self):
        def fail(cap, req, options, **kwargs):
            if options["encoder"] == PEER:
                raise PoolError("invalid_output", "review failed")
            return self.encode(cap, req, options, **kwargs)

        self.worker.side_effect = fail
        out = execute(self.request())
        self.assertNotEqual(out["status"], "ok")
        self.assertFalse(out.get("result"))
        self.assertEqual(self.worker.call_count, 5)
