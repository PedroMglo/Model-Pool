import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from model_pool_mcp.contracts import PoolError
from model_pool_mcp.extended import document_text, prepare_tessdata
from model_pool_mcp.onnx_adapter import Engine, intent_decision


class Stabilization(unittest.TestCase):
    def test_overlay(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "eng.traineddata").touch()
            folder = prepare_tessdata(root, root)
            self.assertTrue((folder / "eng.traineddata").is_file())
            self.assertEqual((folder / "configs/tsv").read_text().strip(), "tessedit_create_tsv 1")
            self.assertFalse((root / "configs").exists())

    def test_document_requires_content_and_success(self):
        for state, text in [("success", " <!-- image --> "), ("success", ""), ("partial_success", "some")]:
            result = SimpleNamespace(status=SimpleNamespace(value=state), errors=[], document=Mock())
            result.document.export_to_markdown.return_value = text
            with self.assertRaises(PoolError):
                document_text(result)

    def test_intent_neutral_and_margin(self):
        engine = object.__new__(Engine)
        engine.np = None
        engine.nli = lambda *_: dict(neutral=0.9, entailment=0.099, contradiction=0.001)
        out = engine.run("classify_intent", dict(text="help", labels=["x", "y"]), "en")
        self.assertTrue(out["abstained"])
        self.assertEqual(out["labels"][0]["score"], 0.099)
        for scores, expected in [([0.99], None), ([0.98, 0.97], None), ([0.92, 0.1], "0")]:
            result = intent_decision([dict(label=str(i), score=v) for i, v in enumerate(scores)])
            self.assertEqual(result["selection"], expected)


@unittest.skipUnless(os.getenv("MODEL_POOL_LIVE") == "1", "requires installed full profile")
class Live(unittest.TestCase):
    def test_real_weights(self):
        import base64
        import subprocess

        from model_pool_mcp.contracts import Request
        from model_pool_mcp.service import execute
        from scripts.make_test_documents import make_documents

        def run(cap, **data):
            out = execute(Request(capabilities=[cap], language="en", inputs=data))
            self.assertEqual(out["status"], "ok", out.get("error"))
            return out["operations"][0]["result"]

        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            make_documents(path)
            for name in ("native.pdf", "scanned.pdf"):
                doc = run(
                    "analyze_document",
                    file_type="pdf",
                    file_b64=base64.b64encode((path / name).read_bytes()).decode(),
                )
                self.assertIn("123.45", doc["markdown"])
                page = run(
                    "read_page",
                    file_type="pdf",
                    file_b64=base64.b64encode((path / name).read_bytes()).decode(),
                )
                self.assertEqual(page["method"], "pdfium_text" if name == "native.pdf" else "tesseract")
                self.assertIn("123.45", page["text"])
                if name == "native.pdf":
                    spatial = run(
                        "read_page", page_order="rows", file_type="pdf",
                        file_b64=base64.b64encode((path / name).read_bytes()).decode(),
                    )
                    self.assertEqual(spatial["method"], "pdfium_rows")
                    self.assertEqual(
                        [spatial["text"][r["start"]:r["end"]] for r in spatial["rows"]],
                        ["MODEL POOL TEST", "Total: 123.45 EUR"],
                    )
            wav = subprocess.check_output(
                [
                    "espeak-ng",
                    "-s",
                    "140",
                    "--stdout",
                    "Please send the invoice to the office before Friday morning.",
                ]
            )
            audio = run("transcribe", file_type="wav", file_b64=base64.b64encode(wav).decode())
            self.assertIn("invoice", " ".join(s["text"] for s in audio["segments"]).lower())
            ner = run(
                "extract_entities",
                text="Ana works at Acme in Lisbon.",
                labels=["person", "organization", "location"],
            )
            self.assertIn(("Ana", "person"), [(e["text"], e["label"]) for e in ner["entities"]])
