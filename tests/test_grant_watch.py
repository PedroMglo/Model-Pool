"""Check the full source set at dispatch, handoff and worker supervision."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from model_pool_mcp import service
from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.resources import supervise


class GrantWatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(
            os.environ,
            XDG_RUNTIME_DIR=temp.name,
            MODEL_POOL_HOME=temp.name,
            MODEL_POOL_CONSUMER="grant-watch",
        )
        env.start()
        self.addCleanup(env.stop)

    def issue(self, name):
        path = self.root / name
        path.write_text("hidden-content\nsecond line")
        token = grant(path)["file_ref"]
        self.addCleanup(revoke, token)
        return token

    def check_rejection(self, out, refs):
        self.assertEqual(out["status"], "error")
        self.assertEqual(out["error"]["code"], "invalid_reference")
        self.assertEqual(out["failure_trace"]["worker_errors"], [])
        for field in ("evidence", "operations", "result", "result_evidence"):
            self.assertNotIn(field, out)
        for word in (*refs, "hidden-content", str(self.root), "vectors"):
            self.assertNotIn(word, json.dumps(out))

    def test_either_grant_can_stop_next_worker(self):
        for index in (0, 1):
            refs = [self.issue("file0.txt"), self.issue("file1.txt")]
            req = Request(
                file_refs=refs,
                capabilities=["align", "compare"],
                inputs={},
                allow_partial=True,
                policy={"include_intermediate": True},
            )

            def finish(cap, *args, check_access, index=index, refs=refs, **kwargs):
                check_access()
                revoke(refs[index])
                return {
                    "capability": cap,
                    "result": {
                        "representation_id": "first",
                        "vectors": [[1, 0], [0, 1]],
                    },
                }

            with patch.object(service, "_run_step", side_effect=finish) as run:
                out = service.execute(req)
            self.check_rejection(out, refs)
            run.assert_called_once()
            self.assertEqual(out["failure_trace"]["worker_attempts"], 1)
            self.assertEqual(out["failure_trace"]["charged_steps"], ["align", "embed"])

    def test_recheck_after_preparation_before_process(self):
        ref = self.issue("sample.py")
        req = Request(file_ref=ref, capabilities=["inspect_python"], inputs={})

        def during_preparation():
            revoke(ref)
            return 50000

        with (
            patch.object(service, "available_mib", side_effect=during_preparation),
            patch.object(service.subprocess, "Popen") as start,
        ):
            out = service.execute(req)
        start.assert_not_called()
        self.check_rejection(out, [ref])

    def test_monitor_terminates_without_echoing_failure(self):
        for cause in (
            PoolError("invalid_reference", "hidden-content"),
            OSError("hidden-content"),
        ):
            check = Mock(side_effect=cause)
            with subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(20)"],
                start_new_session=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as proc:
                with self.assertRaises(PoolError) as err:
                    supervise(proc, "x" * 2000000, 5, 512, 0, check_access=check)
                check.assert_called_once()
                self.assertEqual(err.exception.code, "invalid_reference")
                self.assertNotIn("hidden-content", str(err.exception))
                self.assertIsNotNone(proc.poll())
