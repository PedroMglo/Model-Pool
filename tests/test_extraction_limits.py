"""An OCR or office prefix must never become a complete source by reuse."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.errors import PoolError
from model_pool_mcp.graph import validate
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, preview


class Limits(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home)
        )
        self.worker = self.enterContext(patch("model_pool_mcp.service._run_step"))
        self.worker.side_effect = self.step
        self.cut = True

    def step(self, cap, *args, **kwargs):
        self.assertIn(cap, ("ocr", "analyze_document"))
        return {
            "capability": cap,
            "provenance": {},
            "result": {"text": "Invoice number 3", "truncated": self.cut}
            if cap == "ocr"
            else {"markdown": "Invoice number 3", "tables": [], "truncated": self.cut},
        }

    def inputs(self, ext):
        return {"file_type": ext, "file_b64": "AAAA"}

    def pdf(self, *totals):
        sizes = iter(totals)

        def step(cap, req, **kwargs):
            page = req.inputs.page
            result = {"pages": next(sizes)}
            if cap == "read_page":
                result.update(
                    page=page,
                    text=f"page {page}",
                    truncated=False,
                    method="pdfium_text",
                )
            return {"capability": cap, "provenance": {}, "result": result}

        self.worker.side_effect = step
        return self.inputs("pdf")

    def test_page_scope_is_shared_by_plan_worker_and_evidence(self):
        for prompt, fields, page in (
            ("Read page 3", {}, 3),
            ("Lê a página 2", {"page": 2}, 2),
            ("", {}, 1),
        ):
            req = Request(
                prompt=prompt,
                capabilities=["read_page"],
                inputs={**self.pdf(4), **fields},
            )
            self.assertEqual(preview(req)["planning"]["page"], page)
            out = execute(req)
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(out["result"]["text"], f"page {page}")
            self.assertEqual(out["evidence"][0]["location"]["page"], page)

    def test_pdf_request_conflicts_precede_execution(self):
        for prompt, fields, cap in (
            ("Read page 3", {"page": 1}, "read_page"),
            ('Procura "Porto" na página 2', {"query": "Paris"}, "literal"),
        ):
            data = {**self.inputs("pdf"), **fields}
            req = Request(prompt=prompt, inputs=data, capabilities=[cap])
            for out in (
                preview(req),
                execute(req),
                ask(AskRequest(instruction=prompt, inputs=data)),
            ):
                self.assertEqual(out["error"]["code"], "conflict")
                self.assertFalse(out.get("result"))
        self.worker.assert_not_called()

    def test_pdf_range_never_collapses_to_one_page(self):
        for suffix in (
            "0",
            "100001",
            "-2",
            "2.5",
            "2–4",
            "2 and page 3",
            "2 ou 4",
            "2 e a página 4",
            "1, 2",
            "2a",
        ):
            with self.subTest(suffix=suffix):
                q = f"Read page {suffix}"
                data = self.inputs("pdf")
                self.assertEqual(
                    ask(AskRequest(instruction=q, inputs=data))["status"], "clarify"
                )
                req = Request(capabilities=["read_page"], inputs=data, prompt=q)
                self.assertEqual(execute(req)["error"]["code"], "page")
        self.worker.assert_not_called()

    def test_quoted_page_is_only_a_search_operand(self):
        out = ask(AskRequest(instruction='Find "page 3" on page 2', inputs=self.pdf(4)))
        self.assertEqual(out["result"]["count"], 0)
        self.assertEqual(out["evidence"][0]["location"]["page"], 2)

    def test_long_pdf_does_not_spend_budget_on_a_prefix(self):
        req = Request(
            capabilities=["literal"], inputs={**self.pdf(31), "query": "absent"}
        )
        out = execute(req)
        self.assertEqual(out["error"]["code"], "page")
        self.assertFalse(out.get("result"))
        self.assertEqual(self.worker.call_count, 1)

    def test_document_size_cannot_change_mid_search(self):
        for caps in (["literal"], ["count_pages", "literal"]):
            req = Request(
                capabilities=caps, inputs={**self.pdf(2, 3), "query": "absent"}
            )
            out = execute(req)
            self.assertEqual(out["error"]["code"], "coverage_conflict")
            self.assertFalse(out.get("result"))

    def test_pdf_metadata_is_checked_at_worker_boundary(self):
        good = {
            "page": 1,
            "pages": 4,
            "text": "word",
            "method": "pdfium_text",
            "truncated": False,
        }
        for bad in (
            {"page": True},
            {"page": 2},
            {"pages": True},
            {"pages": 0},
            {"truncated": 0},
            {"text": 123},
        ):
            with self.assertRaises(PoolError):
                validate("read_page", {**good, **bad}, Inputs(page=1))
        for bad in ({}, {"pages": True}, {"pages": -1}):
            with self.assertRaises(PoolError):
                validate("count_pages", bad)

    def test_partial_text_preserved(self):
        for prompt, warning in (
            ("Read the text", "reading is incomplete"),
            ("Lê o texto", "resultado está incompleto"),
        ):
            r = ask(AskRequest(instruction=prompt, inputs=self.inputs("png")))
            self.assertEqual(r["status"], "partial")
            self.assertIn(warning, r["answer"])
            self.assertTrue(r["result"]["truncated"])
            self.assertEqual(r["result"]["pages"][0]["text"], "Invoice number 3")
            self.assertIn("truncated", [e["code"] for e in r["issues"]])
        r = execute(Request(capabilities=["ocr"], inputs=self.inputs("png")))
        self.assertEqual(r["status"], "partial")
        self.assertTrue(r["result"]["truncated"])
        self.assertTrue(r["result_evidence"])

    def test_incomplete_sources_cannot_support_search(self):
        for ext in ("png", "docx", "xlsx", "pptx"):
            with self.subTest(ext=ext):
                inputs = self.inputs(ext)
                r = execute(
                    Request(
                        capabilities=["literal"], inputs={**inputs, "query": "Invoice"}
                    )
                )
                self.assertEqual(r["status"], "error")
                self.assertEqual(r["error"]["code"], "input_limit")
                self.assertFalse(r.get("result"))
                for prompt in ('Find "Invoice"', 'Procura "Invoice"'):
                    answer = ask(AskRequest(instruction=prompt, inputs=inputs))
                    self.assertNotEqual(answer["status"], "ok")
                    self.assertFalse(answer.get("result"))
                    self.assertNotIn("number 3", answer["answer"])

    def test_partial_results_do_not_bypass_the_guard(self):
        req = Request(
            capabilities=["ocr", "literal"],
            inputs={**self.inputs("png"), "query": "Invoice"},
            allow_partial=True,
        )
        r = execute(req)
        self.assertEqual(self.worker.call_count, 1)
        self.assertEqual(r["status"], "partial")
        self.assertIn("input_limit", [e["code"] for e in r["errors"]])
        self.assertNotIn("matches", r["result"])
        self.assertTrue(r["result"]["truncated"])

    def test_complete_source_is_still_shared(self):
        self.cut = False
        req = Request(
            capabilities=["ocr", "literal"],
            inputs={**self.inputs("png"), "query": "Invoice"},
        )
        r = execute(req)
        self.assertEqual(self.worker.call_count, 1)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["result"]["literal"]["count"], 1)

    def test_partial_source_stops_alignment_before_embedding(self):
        files = [
            Path(os.environ["XDG_RUNTIME_DIR"]) / name
            for name in ("left.txt", "right.png")
        ]
        for path in files:
            path.write_bytes(b"Invoice number 3")
        refs = [grant(path)["file_ref"] for path in files]
        try:
            for order in (refs, refs[::-1]):
                r = execute(Request(capabilities=["align"], file_refs=order, inputs={}))
                self.assertEqual(r["error"]["code"], "input_limit")
                self.assertNotIn("embed", r["failure_trace"]["charged_steps"])
        finally:
            for token in refs:
                revoke(token)

    def scan(self, raw, goals=("count", "literal")):
        path = Path(os.environ["XDG_RUNTIME_DIR"]) / "log.txt"
        path.write_bytes(raw)
        token = grant(path)["file_ref"]
        try:
            return execute(
                Request(
                    capabilities=list(goals), file_ref=token, inputs={"query": "Porto"}
                )
            )
        finally:
            revoke(token)

    def test_exact_file_uses_existing_byte_budget(self):
        for prefix in (b"", b"\xef\xbb\xbf"):
            line = "á " * 120000
            line += "x" * (400000 - len(prefix) - len(line.encode()) - 6)
            text = line + "\nPorto"
            out = self.scan(prefix + text.encode())
            self.assertEqual(out["status"], "ok", out.get("error"))
            count = out["result"]["count"]
            self.assertEqual(count["characters"], len(text))
            self.assertEqual(count["lines"], 2)
            self.assertEqual(count["words"], 120002)
            (match,) = out["result"]["literal"]["matches"]
            self.assertEqual((match["line"], match["column"]), (2, 1))
            self.assertEqual(out["execution"]["models_loaded"], 0)
            self.assertEqual(out["execution"]["generative_calls"], 0)
            self.assertEqual(sum(e["capability"] == "text" for e in out["evidence"]), 1)
        self.worker.assert_not_called()

    def test_never_return_results_from_prefix(self):
        for data in (b"Porto" + b"x" * 399996, b"x" * 399999 + "á".encode()):
            out = self.scan(data)
            self.assertFalse(out.get("result"))
            self.assertEqual(out["error"]["code"], "input_limit")
        self.worker.assert_not_called()

    def test_large_text_does_not_enter_retrieval(self):
        out = self.scan(b"Porto" + b"x" * 99996, ("count", "rerank"))
        self.assertFalse(out.get("result"))
        self.assertEqual(out["error"]["code"], "input_limit")
        self.worker.assert_not_called()

    def test_many_matches_preserve_full_count(self):
        out = self.scan(b"Porto\n" * 50000, ("literal",))
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["result"]["count"], 50000)
        self.assertEqual(len(out["result"]["matches"]), 500)
        self.assertTrue(out["result"]["truncated"])
        self.worker.assert_not_called()
