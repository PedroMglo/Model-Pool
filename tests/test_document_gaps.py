"""An unread equation is an explicit limitation of a layout result."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.extended import MARKDOWN_LIMIT, document_output, document_text
from model_pool_mcp.graph import contracts
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute


def output():
    return document_output("Title\n<!-- formula-not-decoded -->\nText", []) | {
        "tables": 0,
        "pages": 1,
        "cell_evidence": [],
    }


class DocumentGaps(unittest.TestCase):
    def test_only_visible_content_counts(self):
        for text in (
            " <!-- formula-not-decoded --> ",
            " " * MARKDOWN_LIMIT + "only text after the cutoff",
            " " * (MARKDOWN_LIMIT - 1) + "<!-- image --> then some text",
            " " * (MARKDOWN_LIMIT - 6) + "<!-- image --> then some text",
        ):
            conversion = SimpleNamespace(
                status=SimpleNamespace(value="success"),
                errors=[],
                document=SimpleNamespace(export_to_markdown=lambda value=text: value),
            )
            with self.assertRaises(PoolError) as caught:
                document_text(conversion)
            self.assertEqual(caught.exception.code, "empty_document")

    def test_markers_are_not_decoded_formulas(self):
        self.assertIn("formulas", contracts()["analyze_document"])
        other = [{"component": "grid_ocr", "code": "inference_failed"}]
        data = document_output(
            "x <!-- FORMULA-NOT-DECODED --> y <!--formula-not-decoded-->", other
        )
        self.assertEqual(data["undecoded_formula_markers"], 2)
        self.assertEqual(len(data["errors"]), 2)
        self.assertEqual(len(other), 1)
        self.assertFalse(
            document_output("formula-not-decoded <!-- image -->", [])["errors"]
        )

    def test_visible_in_both_languages_and_structured_result(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            worker.side_effect = lambda *a, **k: {
                "capability": "analyze_document",
                "result": output(),
                "provenance": {},
            }
            path = Path(home) / "sample.pdf"
            path.write_bytes(b"%PDF-1.7\n")
            token = grant(path)["file_ref"]
            try:
                reply = execute(
                    Request(
                        file_ref=token, capabilities=["analyze_document"], inputs={}
                    )
                )
                self.assertEqual(reply["status"], "partial")
                self.assertEqual(reply["errors"][0]["code"], "formula_not_decoded")
                self.assertEqual(
                    reply["evidence"][0]["location"]["undecoded_formula_markers"], 1
                )
                for q, part in [
                    ("Mostra o layout", "fórmulas"),
                    ("Show the layout", "formulas"),
                ]:
                    out = ask(AskRequest(instruction=q, file_ref=token))
                    self.assertEqual(out["status"], "partial")
                    self.assertIn(part, out["answer"])
                    self.assertIn("Title", out["result"]["markdown"])
            finally:
                revoke(token)
