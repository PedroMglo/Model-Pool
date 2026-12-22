"""Completed, empty model outputs are measurable abstentions without answer evidence."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp import service
from model_pool_mcp.contracts import AskRequest, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.references import grant, revoke


def worker_reply(**changes):
    payload = {
        "result": {"objects": [], "limitations": ["secret"]},
        "peak_worker_rss_kib": 345,
        "timings": {"provider_ms": 85, "load_ms": 70, "inference_ms": 15},
        **changes,
    }
    return json.dumps(payload), "", 232


class NoMatches(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, MODEL_POOL_HOME=str(self.home)))
        self.enterContext(patch.object(service, "available_mib", return_value=20000))
        # This fixture stands in for a provisioned vision worker even when
        # the reduced test environment has no image decoding packages.
        self.module = self.enterContext(
            patch.object(service, "find_spec", return_value=object())
        )
        self.enterContext(
            patch.object(service.shutil, "which", return_value="/fixture/tesseract")
        )
        self.enterContext(
            patch.object(service, "installed", return_value={"revision": "fixture"})
        )
        self.worker = self.enterContext(
            patch.object(service, "supervise", return_value=worker_reply())
        )
        self.process = self.enterContext(
            patch("model_pool_mcp.service.subprocess.Popen")
        )
        self.process.return_value.returncode = 0
        self.request = Request(
            capabilities=["detect_objects"],
            inputs={"file_b64": "AAAA", "file_type": "jpg"},
        )

    def test_missing_runtime_denied_before_launch(self):
        cases = [
            (
                "embed",
                {"texts": ["test"], "embedding_role": "query"},
                ("numpy", "onnxruntime", "tokenizers"),
            ),
            (
                "extract_entities",
                {"texts": ["Alex works here."], "labels": ["person"]},
                ("torch", "gliner", "transformers", "sentencepiece"),
            ),
            (
                "transcribe",
                {"file_type": "wav", "file_b64": "AAAA"},
                ("numpy", "av", "faster_whisper", "ctranslate2"),
            ),
            ("ocr", self.request.inputs, ("PIL", "numpy", "tesseract")),
            (
                "analyze_document",
                {"file_type": "pdf", "file_b64": "AAAA"},
                ("docling", "docling_core", "pypdfium2", "tesseract"),
            ),
        ]
        for cap, inputs, modules in cases:
            for name in modules:
                self.module.side_effect = lambda module, missing=name: (
                    None if module == missing else object()
                )
                with (
                    self.subTest(cap=cap, dependency=name),
                    patch.object(
                        service.shutil,
                        "which",
                        return_value=None
                        if name == "tesseract"
                        else "/fixture/tesseract",
                    ),
                ):
                    req = Request(capabilities=[cap], inputs=inputs)
                    node = service.preview(req)["planning"]["graph"][0]
                    self.assertEqual(node["unavailable"], "dependency_missing")
                    self.assertNotIn("provider", node)
                    self.assertEqual(
                        node["comparison"]["rejected"][0]["missing"], [name]
                    )
                    out = dispatch(req)
                    self.assertEqual(out["error"]["code"], "dependency_missing")
                    self.assertEqual(out["execution"]["models_loaded"], 0)
                    self.assertEqual(out["failure_trace"]["charged_steps"], [cap])
                    self.assertFalse(out.get("result_evidence"))
        self.process.assert_not_called()

    def test_pdf_specific_checks_keep_office_available(self):
        self.module.side_effect = lambda name: None if name == "pypdfium2" else object()
        with patch.object(service.shutil, "which", return_value=None):
            for ext in ("docx", "xlsx", "pptx"):
                node = service.preview(
                    Request(
                        capabilities=["analyze_document"],
                        inputs={"file_type": ext, "file_b64": "AAAA"},
                    )
                )["planning"]["graph"][0]
                self.assertEqual(node["provider"]["id"], "docling-heron")
        self.process.assert_not_called()

    def test_runtime_and_weight_availability_are_separate(self):
        self.module.side_effect = lambda module: None if module == "av" else object()
        with (
            patch(
                "model_pool_mcp.catalog.installed", return_value={"revision": "fixture"}
            ),
            patch.object(service, "gpu", return_value=None),
        ):
            info = service.discover()
        speech = info["families"]["speech"]["transcribe"]
        self.assertIn("whisper-base", speech["providers"])
        self.assertEqual(speech["ready"], [])
        model = next(m for m in info["models"] if m["id"] == "whisper-base")
        self.assertTrue(model["installed"])
        self.assertEqual(model["missing_runtime"], ["av"])
        self.assertIn("e5-small", info["families"]["retrieval"]["embed"]["ready"])

    def test_missing_vision_module_denied_before_launch(self):
        for name in ("PIL", "onnxruntime", "numpy"):
            self.module.side_effect = lambda module, missing=name: (
                None if module == missing else object()
            )
            for cap in ("detect_objects", "embed_image"):
                with self.subTest(module=name, capability=cap):
                    req = Request(capabilities=[cap], inputs=self.request.inputs)
                    plan = service.preview(req)["planning"]["graph"][0]
                    self.assertEqual(plan["unavailable"], "dependency_missing")
                    self.assertNotIn("provider", plan)
                    self.assertEqual(plan["comparison"]["admissible"], [])
                    self.assertEqual(
                        plan["comparison"]["rejected"][0]["reason"],
                        "dependency_missing",
                    )
                    out = dispatch(req)
                    self.assertEqual(out["status"], "error")
                    self.assertEqual(out["error"]["code"], "dependency_missing")
                    self.assertEqual(out["execution"]["models_loaded"], 0)
                    self.assertNotIn("no_matches", out["execution"])
                    self.assertEqual(out["failure_trace"]["charged_steps"], [cap])
        self.process.assert_not_called()

    def test_tokenizer_needed_only_for_clip_query(self):
        self.module.side_effect = lambda name: (
            None if name == "tokenizers" else object()
        )
        for cap in ("detect_objects", "embed_image"):
            req = Request(capabilities=[cap], inputs=self.request.inputs)
            self.assertIn("provider", service.preview(req)["planning"]["graph"][0])
        req = AskRequest(
            instruction='Visual search "a photograph"',
            inputs=self.request.inputs,
            preview=True,
        )
        node = dispatch(req)["plan"]["graph"][0]
        self.assertEqual(node["unavailable"], "dependency_missing")
        denied = dispatch(req.model_copy(update={"preview": False}))
        self.assertEqual(denied["error"]["code"], "dependency_missing")
        self.assertEqual(denied["execution"]["models_loaded"], 0)
        self.process.assert_not_called()

    def test_strict_partial_and_ask(self):
        for req in (
            self.request,
            self.request.model_copy(update={"allow_partial": True}),
            AskRequest(
                instruction="Identify objects in the image.",
                inputs=self.request.inputs,
                presentation="diagnostic",
            ),
        ):
            with self.subTest(req=type(req)):
                out = dispatch(req)
                self.assertEqual(out["status"], "abstain", out)
                self.assertEqual(out["error"]["code"], "empty_result")
                self.assertFalse(out.get("result"))
                self.assertFalse(out.get("evidence"))
                self.assertFalse(out.get("result_evidence"))
                self.assertNotIn("secret", json.dumps(out))
                usage = out["execution"]
                self.assertEqual(usage["models_loaded"], 1)
                self.assertEqual(usage["peak_tree_rss_kib"], 345)
                self.assertEqual(usage["steps_used"], 1)
                self.assertEqual(usage["generative_calls"], 0)
                self.assertEqual(
                    out["failure_trace"]["worker_errors"],
                    [{"capability": "detect_objects", "code": "empty_result"}],
                )
                (entry,) = usage["no_matches"]
                self.assertEqual(entry["model"], "yolos-int8")
                self.assertEqual(entry["revision"], "fixture")
                self.assertEqual(entry["capability"], "detect_objects")
                self.assertGreaterEqual(entry["elapsed_ms"], 0)

    def test_completed_empty_ocr_is_a_measured_abstention(self):
        req = Request(capabilities=["ocr"], inputs=self.request.inputs)
        self.worker.return_value = (
            json.dumps(
                {
                    "error": {"code": "empty_result", "message": "secret"},
                    "peak_worker_rss_kib": 345,
                    "ocr_completed": True,
                }
            ),
            "",
            456,
        )
        for request in (
            req,
            req.model_copy(update={"allow_partial": True}),
            AskRequest(instruction="OCR", inputs=req.inputs, presentation="diagnostic"),
        ):
            with self.subTest(request=type(request)):
                out = dispatch(request)
                self.assertEqual(out["status"], "abstain", out)
                self.assertEqual(out["error"]["code"], "empty_result")
                self.assertFalse(
                    out.get("result")
                    or out.get("result_evidence")
                    or out.get("evidence")
                )
                self.assertNotIn("secret", json.dumps(out))
                usage = out["execution"]
                self.assertEqual(usage["models_loaded"], 1)
                self.assertEqual(usage["steps_used"], 1)
                self.assertEqual(usage["generative_calls"], 0)
                self.assertEqual(usage["peak_tree_rss_kib"], 456)
                (record,) = usage["no_matches"]
                self.assertEqual(record["capability"], "ocr")
                self.assertEqual(record["model"], "tesseract-fast")

    def test_ocr_marker_requires_matching_provider_error_and_measurement(self):
        ocr = Request(capabilities=["ocr"], inputs=self.request.inputs)
        for req, code, marker, peak in (
            (ocr, "empty_result", None, 345),
            (ocr, "empty_result", 1, 345),
            (ocr, "empty_result", True, True),
            (ocr, "worker_failure", True, 345),
            (self.request, "empty_result", True, 345),
            (ocr, "empty_result", True, 99999999),
        ):
            self.worker.return_value = (
                json.dumps(
                    {
                        "error": {"code": code, "message": "failed"},
                        "peak_worker_rss_kib": peak,
                        "ocr_completed": marker,
                    }
                ),
                "",
                232,
            )
            out = dispatch(req)
            self.assertEqual(out["status"], "error", out)
            self.assertEqual(
                out["error"]["code"], "resource_budget" if peak == 99999999 else code
            )
            self.assertNotIn("no_matches", out["execution"])
            self.assertIsNone(out["execution"]["models_loaded"])

    def test_entity_batch_one_load(self):
        req = Request(
            capabilities=["extract_entities"],
            inputs={"entity_batches": [["unused"], ["private"]], "labels": ["company"]},
        )
        self.worker.return_value = worker_reply(
            result={
                "entities": [],
                "text_count": 2,
                "batch_sizes": [1, 1],
                "without_hits": [0, 1],
            }
        )
        out = dispatch(req)
        self.assertEqual(out["status"], "abstain", out)
        usage = out["execution"]
        self.assertEqual(usage["steps_used"], 2)
        self.assertEqual(usage["models_loaded"], 1)
        self.assertEqual(usage["no_matches"][0]["model"], "gliner-multi")
        self.assertNotIn("private", json.dumps(out))
        self.assertNotIn("without_hits", json.dumps(out))

    def test_memory_precedes_empty_search(self):
        with patch.dict(os.environ, MODEL_POOL_MAX_ESTIMATED_MIB="3500"):
            self.worker.return_value = worker_reply(peak_worker_rss_kib=3500 * 1024)
            self.assertEqual(dispatch(self.request)["error"]["code"], "empty_result")
            self.worker.return_value = worker_reply(peak_worker_rss_kib=3500 * 1024 + 1)
            out = dispatch(self.request)
        self.assertEqual(out["error"]["code"], "resource_budget")
        self.assertNotIn("no_matches", out["execution"])
        self.assertIsNone(out["execution"]["models_loaded"])
        self.assertNotIn("secret", json.dumps(out))

    def test_memory_on_deterministic_worker(self):
        req = Request(
            capabilities=["inspect_python"],
            inputs={"code": "pass"},
            policy={"max_mib": 256},
        )
        for peak in (None, True, 0, -1, "1", 256 * 1024 + 1):
            with self.subTest(peak=peak):
                self.worker.return_value = worker_reply(peak_worker_rss_kib=peak)
                out = dispatch(req)
                self.assertEqual(
                    out["error"]["code"],
                    "resource_budget" if peak == 256 * 1024 + 1 else "worker_failure",
                )
                self.assertEqual(out["execution"]["models_loaded"], 0)
                self.assertNotIn("secret", json.dumps(out))

    def test_refusal_from_worker_drops_message(self):
        payload = {"error": {"code": "resource_budget", "message": "secret"}}
        self.worker.return_value = (json.dumps(payload), "", 232)
        out = dispatch(self.request)
        self.assertEqual(out["execution"]["memory_failure"]["cause"], "worker_refusal")
        self.assertEqual(out["error"]["code"], "resource_budget")
        self.assertNotIn("secret", json.dumps(out))

    def test_missing_or_inconsistent_measurements(self):
        for changes in (
            {"peak_worker_rss_kib": True},
            {"peak_worker_rss_kib": 0},
            {"timings": {"provider_ms": 44, "load_ms": 40, "inference_ms": 10}},
            {"timings": {"provider_ms": 10, "load_ms": True, "inference_ms": 9}},
            {"timings": None},
            {"result": {"objects": None}},
            {"result": {}},
            {"error": {"code": "empty_result", "message": "empty"}},
        ):
            with self.subTest(changes=changes):
                self.worker.return_value = worker_reply(**changes)
                out = dispatch(self.request)
                self.assertEqual(out["status"], "error")
                self.assertIsNone(out["execution"]["models_loaded"])
                self.assertNotIn("no_matches", out["execution"])

    def test_incomplete_empty_batch_is_not_a_completed_search(self):
        req = Request(
            capabilities=["extract_entities"],
            inputs={"entity_batches": [["private"], ["other"]], "labels": ["person"]},
        )
        for metadata in (
            {},
            {"text_count": 1, "batch_sizes": [1], "without_hits": [0]},
            {"text_count": 2, "batch_sizes": [2], "without_hits": [0, 1]},
            {"text_count": 2, "batch_sizes": [1, 1], "without_hits": [1]},
            {"text_count": 2, "batch_sizes": [1, 1], "without_hits": [False, True]},
        ):
            with self.subTest(metadata=metadata):
                self.worker.return_value = worker_reply(
                    result={"entities": [], **metadata}
                )
                out = dispatch(req)
                self.assertEqual(out["status"], "error")
                self.assertEqual(out["error"]["code"], "invalid_output")
                self.assertNotIn("no_matches", out["execution"])
                self.assertIsNone(out["execution"]["models_loaded"])
                self.assertNotIn("private", json.dumps(out))

    def test_mixed_success(self):
        req = Request(
            capabilities=["embed", "extract_entities"],
            inputs={"texts": ["ola"], "embedding_role": "query", "labels": ["person"]},
            allow_partial=True,
        )
        self.worker.return_value = worker_reply(
            result={
                "entities": [],
                "without_hits": [0],
                "text_count": 1,
                "batch_sizes": [1],
            }
        )
        step = service._run_step

        def mixed(cap, *args, **kwargs):
            if cap == "embed":
                return {
                    "capability": cap,
                    "provenance": {"model": "fast"},
                    "result": {"vectors": [[1, 2]], "representation_id": "test"},
                }
            return step(cap, *args, **kwargs)

        with patch.object(service, "_run_step", side_effect=mixed):
            out = dispatch(req)
        self.assertEqual(out["status"], "partial", out)
        self.assertEqual(out["execution"]["models_loaded"], 2)
        self.assertEqual(len(out["execution"]["no_matches"]), 1)
        self.assertEqual([r["capability"] for r in out["evidence"]], ["embed"])

    def test_revocation(self):
        path = self.home / "private.jpg"
        path.write_bytes(b"abc")
        ref = grant(path)["file_ref"]

        def deny(*args, **kwargs):
            revoke(ref)
            return worker_reply()

        self.worker.side_effect = deny
        out = dispatch(
            Request(capabilities=["detect_objects"], inputs={}, file_ref=ref)
        )
        self.worker.assert_called_once()
        self.assertEqual(out["error"]["code"], "invalid_reference")
        for value in ("empty_result", "no_matches", "fixture", "private", ref):
            self.assertNotIn(value, json.dumps(out))

    def test_preview_and_exclusion(self):
        plan = service.preview(self.request)
        self.assertEqual(plan["status"], "preview")
        self.assertEqual(plan["execution"]["models_loaded"], 0)
        self.request.policy.exclude_models = ["yolos-int8"]
        out = dispatch(self.request)
        self.assertNotIn("no_matches", out["execution"])
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.process.assert_not_called()
