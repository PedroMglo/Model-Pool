"""Run ledger checks on project sources while keeping wheel-based trials isolated."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from check import HERE


class Ledger(unittest.TestCase):
    def test_missing_and_failed_audits_are_distinct(self):
        from additional_records import audited_tables
        from readiness import audit

        good = next(audited_tables("wheel-inventory"))
        missing = good.model_copy(update={"decisions": None})
        bad = good.decisions.model_copy(
            update={
                "leaks": 1,
                "verified": 0,
                "traced": 0,
                "correct": 0,
                "selected_correctly": None,
            }
        )
        empty = good.decisions.model_copy(
            update={
                "accepted": 0,
                "correct": 0,
                "verified": 0,
                "selected_correctly": 0,
                "unambiguous": 0,
                "leaks": None,
            }
        )
        rows = [
            good,
            missing,
            *(good.model_copy(update={"decisions": d}) for d in (bad, empty)),
        ]
        for field in ("precision", "verification"):
            self.assertEqual(
                audit(rows)[field], {"met": 1, "failed": 1, "empty": 1, "unknown": 1}
            )
        self.assertEqual(audit(rows)["selection"], {"met": 1, "empty": 1, "unknown": 2})
        self.assertEqual(audit(rows)["leaks"], {"met": 1, "failed": 1, "unknown": 2})
        self.assertEqual(audit(rows)["trace"], {"met": 2, "failed": 1, "unknown": 1})
        other = good.model_copy(
            update={"scope": good.scope.model_copy(update={"channel": "component"})}
        )
        self.assertEqual(audit([*rows, other]), audit(rows))

    def test_published_family_report(self):
        run = subprocess.run(
            [sys.executable, str(HERE / "readiness.py")],
            env={**os.environ, "PYTHONPATH": str(HERE.parent / "src")},
            capture_output=True,
            check=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(run.stdout, (HERE / "readiness.md").read_text())

    def test_rebuild_and_tamper(self):
        def run(*args):
            return subprocess.run(
                [sys.executable, str(HERE / "ledger.py"), *args],
                env={**os.environ, "PYTHONPATH": str(HERE.parent / "src")},
                capture_output=True,
                check=False,
                text=True,
                timeout=30,
            )

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for args in ([], [], ["--check"]):
                result = run("--directory", temp, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    result.stdout, (HERE / "results/ledger.json").read_text()
                )
            first, second, *_ = sorted(path.glob("*.json"))
            first.write_bytes(second.read_bytes())
            for args in ([], ["--check"]):
                result = run("--directory", temp, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Modified evidence", result.stderr)
