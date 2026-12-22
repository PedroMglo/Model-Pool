"""Source language must not depend on the language of the instruction."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, Request
from model_pool_mcp.daily import Run, ask
from model_pool_mcp.graph import contracts
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, preview


class OCRLanguage(unittest.TestCase):
    def test_isolation(self):
        for prompt in ("Lê a página 1", "Read page 1"):
            req = AskRequest(instruction=prompt, inputs={"ocr_language": "en"})
            run = Run(req, object(), "pdf")
            for cap in ("read_page", "ocr", "analyze_document"):
                self.assertEqual(run.worker_settings(cap)[0], "en")
            self.assertEqual(run.worker_settings("transcribe")[0], "multilingual")
            self.assertEqual(run.worker_settings("analyze_video")[0], "multilingual")
        with self.assertRaises(ValueError):
            Inputs(ocr_language="auto")

    def test_default_and_discovery(self):
        req = AskRequest(instruction="Read page 1")
        self.assertEqual(
            Run(req, object(), "pdf").worker_settings("ocr")[0], "multilingual"
        )
        for cap in ("ocr", "read_page", "analyze_document", "analyze_video"):
            self.assertIn("en", contracts()[cap]["ocr_language"])
        self.assertNotIn("ocr_language", contracts()["transcribe"])

    def test_planning(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            req = Request(
                capabilities=["read_page"],
                language="pt",
                inputs={"file_type": "pdf", "file_b64": "AAAA", "ocr_language": "en"},
            )
            out = preview(req)
            self.assertEqual(out["status"], "preview")
            graph = out["planning"]["graph"]
            self.assertEqual(
                [n["ocr_language"] for n in graph if n["capability"] == "ocr"], ["en"]
            )
            self.assertFalse(out["execution"]["steps"])

    @unittest.skipUnless(os.getenv("MODEL_POOL_LIVE") == "1", "requires full profile")
    def test_real_raster(self):
        from PIL import Image, ImageDraw

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, XDG_RUNTIME_DIR=folder),
        ):
            path = Path(folder) / "page.pdf"
            image = Image.new("RGB", (640, 180), "white")
            ImageDraw.Draw(image).text(
                (40, 60), "Offline reading probe", fill="black", font_size=38
            )
            image.save(path)
            ref = grant(path)["file_ref"]
            try:
                # Spatial ordering must never infer an unrequested OCR fallback.
                refused = execute(
                    Request(
                        file_ref=ref,
                        capabilities=["read_page"],
                        inputs={"page_order": "rows"},
                    )
                )
                self.assertEqual(refused["error"]["code"], "empty_document")
                self.assertEqual(refused["execution"]["models_loaded"], 0)
                self.assertFalse(refused.get("result"))
                base = {"file_ref": ref, "inputs": {"page": 1, "ocr_language": "en"}}
                result = execute(
                    Request(**base, capabilities=["read_page"], language="pt")
                )
                text = result["result"]["text"]
                self.assertIn("Offline", text)
                self.assertEqual(
                    result["evidence"][0]["provenance"]["ocr_language"], "en"
                )
                for prompt in ("Lê a página 1", "Read page 1"):
                    other = ask(AskRequest(**base, instruction=prompt))
                    self.assertEqual(other["result"]["pages"][0]["text"], text)
                    self.assertEqual(
                        other["evidence"][0]["provenance"]["ocr_language"], "en"
                    )
            finally:
                revoke(ref)
