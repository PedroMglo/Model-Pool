import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from model_pool_mcp import worker
from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.diagnostics import doctor
from model_pool_mcp.extended import specialized
from model_pool_mcp.service import execute


class DiagnosticsTests(unittest.TestCase):
    def test_worker_traceback_only_opt_in(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                out, err = io.StringIO(), io.StringIO()
                job = {"capability": "extract_entities", "engine": "gliner-cpu", "diagnostics": enabled}
                with patch("sys.stdin", io.StringIO(json.dumps(job))), \
                     patch("model_pool_mcp.extended.specialized", side_effect=AttributeError("private sentinel")), \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    worker.main()
                self.assertEqual(json.loads(out.getvalue())["error"]["message"], "AttributeError")
                self.assertNotIn("private sentinel", out.getvalue())
                self.assertEqual("private sentinel" in err.getvalue(), enabled)

    def test_service_stderr_only_opt_in(self):
        req = Request(capabilities=["inspect_python"], inputs={"code": "pass"})
        for enabled in (False, True):
            with tempfile.TemporaryDirectory() as home, \
                 patch.dict(os.environ, {"MODEL_POOL_HOME": home}), \
                 patch("model_pool_mcp.service.subprocess.Popen") as popen, \
                 contextlib.redirect_stderr(io.StringIO()) as err:
                proc = popen.return_value
                proc.returncode = 0
                proc.communicate.return_value = ('{"error":{"code":"inference_failure","message":"TypeError"}}', "private sentinel")
                result = execute(req, diagnostics=enabled)
                self.assertEqual(result["error"]["message"], "TypeError")
                self.assertEqual("private sentinel" in err.getvalue(), enabled)
                sent = json.loads(proc.communicate.call_args.args[0])
                self.assertEqual(sent["diagnostics"], enabled)

    def test_request_cannot_enable_diagnostics(self):
        with self.assertRaises(ValueError):
            Request.model_validate({"inputs": {}, "diagnostics": True})

    def test_doctor_versions(self):
        report = doctor()
        self.assertEqual(report["status"], "ok")
        self.assertIn("av", report["packages"])
        self.assertIn("docling-ibm-models", report["packages"])

    @unittest.skipUnless(find_spec("PIL") and
                         find_spec("numpy"), "vision profile")
    def test_empty_ocr_distinguished(self):
        with tempfile.TemporaryDirectory() as d, \
             patch("model_pool_mcp.extended.shutil.which", return_value="/usr/bin/tesseract"), \
             patch("model_pool_mcp.extended.subprocess.run") as run:
            job = {"capability":"ocr", "directory":d, "language":"en",
                   "inputs":{"file_type":"png","file_b64":"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="}}
            for output in (b"", b"  \n", b"TEST"):
                run.return_value = subprocess.CompletedProcess([],0,stdout=output,stderr=b"")
                if output.strip():
                    self.assertEqual(specialized(job)["text"],"TEST")
                else:
                    with self.assertRaises(PoolError) as error:
                        specialized(job)
                    self.assertEqual(error.exception.code,"empty_result")
