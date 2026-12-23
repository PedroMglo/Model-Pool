"""Synthetic live fixtures test worker paths without provisioning weights."""

import base64
import os
import tempfile
import unittest
from pathlib import Path

from fixtures.knowledge.documents import generate

from model_pool_mcp.contracts import Request
from model_pool_mcp.service import execute


@unittest.skipUnless(
    os.getenv("MODEL_POOL_TEST_LIVE_MODELS") == "1", "Needs installed models"
)
class DocumentWorkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        generate(cls.root)

    def call(self, cap, name, language="en", **inputs):
        blob = base64.b64encode((self.root / name).read_bytes()).decode()
        return execute(
            Request(
                capabilities=[cap],
                language=language,
                inputs={
                    "file_type": "pdf",
                    "file_b64": blob,
                    **inputs,
                },
            )
        )

    def test_native_scanned_hybrid_and_empty_pages(self):
        for i, kind, expected in (
            (1, "native", "MODEL POOL TEST"),
            (2, "scanned_candidate", "Documento de teste"),
            (4, "hybrid_candidate", "The pool opens at eight"),
        ):
            with self.subTest(page=i):
                out = self.call(
                    "read_page",
                    "combined.pdf",
                    "multilingual",
                    page=i,
                    page_order="scan",
                )
                self.assertEqual(out["status"], "ok", out.get("errors"))
                row = out["result"]
                self.assertEqual(
                    (row["page"], row["pages"], row["page_kind"]), (i, 5, kind)
                )
                self.assertIn(expected, row["text"])
                self.assertEqual(row["ocr_attempted"], i != 1)
                self.assertFalse(row["truncated"])
        empty = self.call("read_page", "combined.pdf", page=3, page_order="scan")
        self.assertEqual(empty["error"]["code"], "empty_document")

    def test_docling_range_preserves_page_identity_and_cells(self):
        out = self.call("analyze_document", "combined.pdf", document_pages=[5, 5])
        self.assertEqual(out["status"], "ok", out.get("errors"))
        layout = out["result"]["layout"]
        self.assertEqual(layout["range"], [5, 5])
        self.assertEqual(layout["total_pages"], 5)
        self.assertTrue(
            all(ref["page"] == 5 for b in layout["blocks"] for ref in b["references"])
        )
        self.assertTrue(
            any(block.get("table", {}).get("cells") for block in layout["blocks"])
        )

    def test_gliner_exact_portuguese_and_english_spans(self):
        examples = [
            (
                "pt",
                "Maria Silva trabalha na Universidade de Lisboa em Portugal.",
                {"Maria Silva", "Universidade de Lisboa", "Portugal"},
            ),
            (
                "en",
                "Mary Smith works at the University of Oxford in England.",
                {"Mary Smith", "University of Oxford", "England"},
            ),
        ]
        for lang, line, expected in examples:
            out = execute(
                Request(
                    capabilities=["extract_entities"],
                    language=lang,
                    inputs={
                        "text": line,
                        "labels": ["person", "organization", "country"],
                    },
                )
            )
            self.assertEqual(out["status"], "ok", out.get("errors"))
            spans = out["result"]["entities"]
            self.assertEqual(
                {line[row["start"] : row["end"]] for row in spans}, expected
            )
