"""An isolated child may stop its own group only after losing a verified owner."""

import json
import os
import signal
import subprocess
import sys
import unittest
from unittest.mock import patch

from model_pool_mcp.errors import PoolError
from model_pool_mcp.worker import _watch_supervisor


class WorkerOwner(unittest.TestCase):
    def test_require_private_session_and_valid_owner(self):
        for owner, session, group in [
            (True, 9, 9),
            (0, 9, 9),
            (11, 4, 9),
            (11, 9, 4),
            (12, 9, 9),
        ]:
            with (
                self.subTest(owner=owner, session=session, group=group),
                patch("os.getpid", return_value=9),
                patch("os.getppid", return_value=11),
                patch("os.getsid", return_value=session),
                patch("os.getpgrp", return_value=group),
                patch("os.killpg") as kill,
                patch("threading.Thread") as thread,
            ):
                with self.assertRaises(PoolError):
                    _watch_supervisor(owner)
                kill.assert_not_called()
                thread.assert_not_called()

    def test_parent_lost_after_handshake(self):
        # Simulate reparenting inside a disposable, isolated process. Only this
        # child's actual group receives a signal, never the test runner.
        code = """
import os, time
from model_pool_mcp.worker import _watch_supervisor
_watch_supervisor(os.getppid())
os.getppid=lambda:0
time.sleep(3)
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            check=False,
            start_new_session=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, -signal.SIGKILL)

    def test_startup_race_refuses_job_before_execution(self):
        job = {
            "supervisor_pid": os.getpid() + 1,
            "capability": "inspect_python",
            "inputs": {"code": "pass"},
        }
        result = subprocess.run(
            [sys.executable, "-m", "model_pool_mcp.worker"],
            input=json.dumps(job),
            text=True,
            capture_output=True,
            start_new_session=True,
            timeout=10,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "worker_failure")
