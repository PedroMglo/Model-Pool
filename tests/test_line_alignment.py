"""Preserve original TXT lines and explicit cost limits when aligning long rows."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.decisions import decide
from model_pool_mcp.presentation import render
from model_pool_mcp.references import grant
from model_pool_mcp.service import EncoderLimit, execute, preview


class LineTests(unittest.TestCase):
    def test_alignment_language_without_article(self):
        for text, lang in (("Alinhar passagens", "pt"), ("Align the passages", "en")):
            d = decide(text, "txt", Inputs())
            self.assertEqual((d.goals, d.language), (["align"], lang))

    def test_visible_subset_keeps_offsets(self):
        hit = {
            "source": {"page": 2, "line": 3, "column": 902, "text": "text"},
            "target": {"line": 6, "text": "linha"},
            "cosine": 0.85,
        }
        for count in (10, 11):
            answer = render(
                "align",
                {"alignments": [hit] * count},
                lambda pt, en: en,
                None,
                rank_fusion=False,
            )
            self.assertEqual(answer.count('p.2 L3 C902 "text" ↔ L6 "linha"'), 10)
            self.assertEqual("Showing 10 of 11" in answer, count > 10)
        record = {"source_index": 0, "target_index": 2, "support": 2}
        response = render(
            "align",
            {"records": {"links": [record] * 11, "size": 2}},
            lambda pt, en: pt,
            None,
            rank_fusion=False,
        )
        self.assertIn("Mostram-se 10 de 11 pares", response)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for ctx in (
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=folder.name,
                XDG_RUNTIME_DIR=folder.name,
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

    def request(self, lines, *, suffix="txt", policy=None, **inputs):
        refs = []
        for i, side in enumerate((lines, lines[::-1])):
            f = self.root / f"{i}.{suffix}"
            f.write_bytes(("\r\n".join(side) + "\r\n").encode())
            refs.append(grant(f)["file_ref"])
        return Request(
            capabilities=["align"],
            file_refs=refs,
            inputs={"alignment_unit": "line", **inputs},
            policy=policy or {},
        )

    @staticmethod
    def encode(cap, req, options, **kwargs):
        texts = [*req.inputs.texts, *options["additional_passages"]]
        return {
            "capability": cap,
            "result": {
                "representation_id": options["encoder"] or "one",
                "vectors": [[int(v[0] == k) for k in "abcd"] for v in texts],
                "fragment_counts": [3 if len(v) > 900 else 1 for v in texts],
            },
        }

    def failed_side(self, req, error):
        first = {
            "capability": "embed",
            "result": {"vectors": [[1, 0], [0, 1]], "representation_id": "one"},
            "provenance": {"model": "e5-small", "revision": "e" * 40},
            "peak_tree_rss_kib": 123,
        }
        with patch(
            "model_pool_mcp.service._run_step", side_effect=[first, error]
        ) as worker:
            row = ask(req) if isinstance(req, AskRequest) else execute(req)
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(
            row["execution"]["steps_used"], 3 + int(row["status"] == "partial")
        )
        self.assertEqual(row["failure_trace"]["worker_attempts"], 2)
        self.assertEqual(
            row["failure_trace"]["worker_errors"],
            [{"capability": "embed", "code": error.code}],
        )
        self.assertNotIn("vectors", json.dumps(row))
        return row

    def test_failed_second_side_never_delivers_first(self):
        req = self.request(
            ["private-input", "another"], policy={"include_intermediate": True}
        )
        for error in (
            EncoderLimit("embed", "e5-small", "e" * 40, 235, 5),
            PoolError("worker_failed", "private-worker-detail"),
        ):
            for candidate in (
                req,
                req.model_copy(update={"allow_partial": True}),
                *(
                    AskRequest(
                        instruction=prompt,
                        file_refs=req.file_refs,
                        policy=req.policy,
                        presentation=view,
                    )
                    for prompt in ("Alinha as passagens", "Align the passages")
                    for view in ("diagnostic", "normal", "structured")
                ),
            ):
                with self.subTest(error=error.code, kind=type(candidate).__name__):
                    out = self.failed_side(candidate, error)
                    self.assertEqual(out["status"], "error")
                    self.assertEqual(out["error"]["code"], error.code)
                    self.assertNotIn("private-", json.dumps(out))
                    for field in (
                        "result",
                        "operations",
                        "evidence",
                        "result_evidence",
                    ):
                        self.assertFalse(out.get(field))
                    if error.code == "token_limit":
                        self.assertEqual(out["execution"]["models_loaded"], 2)
                        self.assertEqual(out["execution"]["peak_tree_rss_kib"], 235)
                    else:
                        self.assertIsNone(out["execution"]["models_loaded"])

    def test_partial_compare_retains_only_its_ancestry(self):
        for caps in (["compare", "align"], ["align", "compare"]):
            req = self.request(
                ["a", "b"],
                alignment_unit="passage",
                policy={"include_intermediate": True},
            )
            req = req.model_copy(update={"capabilities": caps, "allow_partial": True})
            out = self.failed_side(
                req, EncoderLimit("embed", "e5-small", "e" * 40, 235, 5)
            )
            self.assertEqual(out["status"], "partial")
            self.assertEqual(out["execution"]["models_loaded"], 2)
            standalone = execute(req.model_copy(update={"capabilities": ["compare"]}))
            self.assertEqual(standalone["status"], "ok")
            self.assertEqual(out["result"], standalone["result"])
            self.assertEqual([o["capability"] for o in out["operations"]], ["compare"])
            self.assertEqual(set(out["result_evidence"]), {"compare"})
            entries = out["evidence"]
            self.assertEqual(len(entries), 3)
            self.assertEqual(entries[-1]["capability"], "compare")
            self.assertEqual(
                set(entries[-1]["depends_on"]), {e["id"] for e in entries[:-1]}
            )

    def test_alignment_budget_and_refusal_are_distinct(self):
        req = self.request(["a", "b"], alignment_mode="centered")
        for policy, code, status in (
            ({"max_steps": 1}, "step_budget", "error"),
            ({}, "ambiguous_alignment", "abstain"),
        ):
            with patch("model_pool_mcp.service._run_step") as worker:
                out = ask(
                    AskRequest(
                        instruction="Align the passages",
                        file_refs=req.file_refs,
                        inputs=req.inputs,
                        policy=policy,
                        presentation="diagnostic",
                    )
                )
            worker.assert_not_called()
            self.assertEqual((out["status"], out["error"]["code"]), (status, code))
            self.assertEqual(out["failure_trace"]["charged_steps"], ["align"])
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertFalse(out.get("evidence"))

    def test_offsets_and_cost(self):
        lines = ["a" + "í" * 4095, "b  ", "c", "d"]
        with patch(
            "model_pool_mcp.service._run_step", side_effect=self.encode
        ) as worker:
            for mode, count in (("reciprocal", 2), ("consensus", 4)):
                req = self.request(
                    lines, alignment_overflow="pool", alignment_mode=mode
                )
                plan = preview(req)["planning"]
                self.assertEqual(plan["alignment_unit"], "line")
                self.assertEqual(plan["cost_review"]["alignment"]["passages"], [4, 4])
                self.assertEqual(plan["cost_review"]["required_steps"], count + 1)
                worker.assert_not_called()
                out = execute(req)
                self.assertEqual(out["status"], "ok", out.get("error"))
                self.assertEqual(out["execution"]["steps_used"], count + 1)
                self.assertEqual(worker.call_count, count)
                self.assertEqual(out["result"]["alignment_unit"], "line")
                for hit in out["result"]["alignments"]:
                    source = hit["source"]
                    self.assertEqual(source["column"], 1)
                    self.assertEqual(source["text"], lines[source["line"] - 1])
                    self.assertEqual(source["line"] + hit["target"]["line"], 5)
                for ev in out["evidence"][:-1]:
                    if ev["capability"] == "embed":
                        self.assertEqual(ev["location"]["first_line"], 1)
                        self.assertEqual(sum(ev["location"]["fragment_counts"]), 6)
                worker.reset_mock()

    def test_default_and_record_boundaries(self):
        lines = ["a" * 1600, "b", "c", "d"]
        default = self.request(lines, alignment_unit="passage")
        self.assertEqual(
            preview(default)["planning"]["cost_review"]["alignment"]["passages"], [5, 5]
        )
        records = self.request(
            lines,
            alignment_records={"size": 2, "minimum": 2},
            alignment_overflow="pool",
        )
        with patch("model_pool_mcp.service._run_step", side_effect=self.encode):
            out = execute(records)
            self.assertEqual(out["result"]["records"]["counts"], [2, 2])
            self.assertEqual(out["result"]["records"]["unmatched"], [0, 0])

    def test_refusals(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for lines, code in (
                (["a" * 4097], "invalid_input"),
                (["a", " ", "b"], "invalid_input"),
                (["a"] * 257, "passage_limit"),
            ):
                req = self.request(lines)
                self.assertIn(code, preview(req)["planning"]["cost_review"]["blockers"])
                self.assertEqual(execute(req)["error"]["code"], code)
            for req in (
                self.request(["a", "b"], suffix="md"),
                self.request(["a", "b"], policy={"risk": "critical"}),
                self.request(["a", "b"], policy={"minimum_quality": "qualified"}),
                self.request(["a"] * 17, policy={"max_steps": 4}),
            ):
                self.assertNotEqual(execute(req)["status"], "ok")
            worker.assert_not_called()
        for mode in ("assignment", "cascade", "adaptive", "dual_cosine"):
            with self.assertRaises(ValueError):
                Inputs(
                    alignment_mode=mode,
                    alignment_unit="line",
                    alignment_error_cost=10 if mode == "adaptive" else None,
                )

    def test_centered_single_encoder(self):
        req = self.request(["a", "b", "c", "d"], alignment_mode="centered")
        with patch(
            "model_pool_mcp.service._run_step", side_effect=self.encode
        ) as worker:
            plan = preview(req)["planning"]
            self.assertEqual(plan["cost_review"]["required_steps"], 3)
            self.assertEqual(
                plan["cost_review"]["alignment"]["centering"]["minimum_pairs"], 3
            )
            worker.assert_not_called()
            out = execute(req)
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(worker.call_count, 2)
            result = out["result"]
            self.assertEqual(result["method"], "centered")
            self.assertEqual(result["unmatched"], [0, 0])
            self.assertEqual(result["centering"]["separated_pairs"], 4)
            for hit in result["alignments"]:
                self.assertEqual(hit["source"]["line"] + hit["target"]["line"], 5)
                self.assertAlmostEqual(hit["centering"]["score"], 2.5)
            raw = execute(self.request(["a", "b", "c", "d"]))["result"]
            self.assertNotIn("centering", raw)

    def test_centered_eligibility(self):
        for extra in (
            {},
            {"alignment_unit": "line", "alignment_records": {"size": 2, "minimum": 2}},
            {"alignment_unit": "line", "alignment_guard": "margin"},
        ):
            with self.assertRaises(ValueError):
                Inputs(alignment_mode="centered", **extra)
        with patch("model_pool_mcp.service._run_step") as worker:
            req = self.request(["a", "b"], alignment_mode="centered")
            self.assertIn(
                "ambiguous_alignment",
                preview(req)["planning"]["cost_review"]["blockers"],
            )
            self.assertEqual(execute(req)["error"]["code"], "ambiguous_alignment")
            for policy in (
                {"risk": "critical"},
                {"minimum_quality": "qualified"},
                {"max_steps": 2},
            ):
                self.assertNotEqual(
                    execute(
                        self.request(
                            ["a", "b", "c"], alignment_mode="centered", policy=policy
                        )
                    )["status"],
                    "ok",
                )
            worker.assert_not_called()

    def test_centered_insufficient_support(self):
        def measured(*args, **kwargs):
            output = self.encode(*args, **kwargs)
            output.update(provenance={"model": "e5-small"}, peak_tree_rss_kib=100)
            return output

        with patch("model_pool_mcp.service._run_step", side_effect=measured):
            for lines, code in (
                (["a"] * 4, "ambiguous_alignment"),
                (["a", "a", "b", "b", "c", "d"], "insufficient_alignment_support"),
            ):
                out = execute(self.request(lines, alignment_mode="centered"))
                self.assertEqual(out["error"]["code"], code)
                self.assertNotIn("alignments", out.get("result") or {})
                self.assertEqual(out["execution"]["models_loaded"], 2)

    def test_centered_support_after_quantity_veto(self):
        req = self.request(
            ["a 1 s", "b 2 s", "c 3 s", "d 4 s"],
            alignment_mode="centered",
            alignment_guard="quantities",
        )
        (self.root / "1.txt").write_text("a 9 s\nb 9 s\nc 3 s\nd 4 s")
        req = req.model_copy(
            update={
                "file_refs": [req.file_refs[0], grant(self.root / "1.txt")["file_ref"]]
            }
        )
        with patch("model_pool_mcp.service._run_step", side_effect=self.encode):
            self.assertEqual(
                execute(req)["error"]["code"], "insufficient_alignment_support"
            )

    def test_centered_own_support_excluded(self):
        from model_pool_mcp.search import _centered_links, _centering_limits

        scores = [[1.0, 0.0, 0.0], [0.0, 0.1, 0.0], [0.0, 0.0, 0.1]]
        proof = _centered_links(
            scores, [(0, 0), (1, 1), (2, 2)], _centering_limits(3, 3), lambda: None
        )
        self.assertAlmostEqual(proof[0, 0]["support"], 0.1)
        self.assertAlmostEqual(proof[1, 1]["support"], 1.0)
        self.assertEqual(
            _centered_links(scores, [(0, 0)], _centering_limits(3, 3), lambda: None), {}
        )
