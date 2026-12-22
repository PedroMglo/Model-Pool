"""Audit the recorded scopes, reject altered controls and probe the observer."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import audited_pairs as t
import audited_records as audit
import audited_score as score
import audited_selection as selection
from check import HERE, digest
from squad_context import read

from model_pool_mcp.qualification import SelectionLimits, select, select_with_stress


class AuditedAlignment(unittest.TestCase):
    def test_denominators(self):
        rows = list(audit.records())
        self.assertEqual(len({r.key for r in rows}), 60)
        direct = [r for r in rows if r.scope.channel == "ask"]
        self.assertEqual(len(direct), 54)
        self.assertEqual(sum(r.decisions.unambiguous for r in direct), 108)
        self.assertTrue(
            all(
                r.decisions.selected_correctly == 2
                and r.decisions.traced == r.cases == 160
                for r in direct
            )
        )
        self.assertTrue(
            all(
                "not_mcp" in r.blockers()
                for r in rows
                if r.scope.channel == "reference"
            )
        )
        for r in direct:
            self.assertEqual(
                "no_independent_evaluation" in r.blockers(),
                r.scope.split == "diagnostic",
            )
            self.assertNotIn("missing_audit", r.blockers())

    def test_offline_review(self):
        saved = read(selection.OUTPUT)
        self.assertEqual(saved["script"], digest(HERE / "audited_selection.py"))
        self.assertEqual(saved["records"], digest(HERE / "audited_records.py"))
        self.assertEqual(saved["data"], digest(score.OUTPUT))
        self.assertEqual(saved["plan"], digest(t.PLAN))
        self.assertEqual(saved["wheel"], read(t.PLAN)["wheel"])
        rows, base = selection.inputs()
        limits = SelectionLimits(**selection.LIMITS)
        self.assertEqual(saved["select"], select(base, limits))
        self.assertEqual(saved["stress"], select_with_stress(rows, limits))
        self.assertFalse(saved["stress"]["promotion"])
        self.assertEqual(len(saved["stress"]["origins"]), 3)

    def test_interpreter_audit(self):
        with tempfile.TemporaryDirectory() as h:
            path = Path(h) / "events"
            env = {
                **os.environ,
                "PYTHONPATH": str(t.OBS),
                "MODEL_POOL_TEST_EVENTS": str(path),
                "HF_HUB_OFFLINE": "0",
                "TRANSFORMERS_OFFLINE": "1",
            }
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    'import sys; sys.audit("socket.connect",None,("hidden",0)); sys.audit("urllib.Request","private");sys.audit("cpython.run_module","model_pool_mcp.worker")',
                ],
                check=True,
                env=env,
            )
            self.assertEqual(
                path.read_text().splitlines(),
                ["started", "socket.connect", "urllib.Request", "online_worker"],
            )
            with self.assertRaises(ValueError):
                t.events(path, 0, 0, 1)

    def test_privacy(self):
        t.private_check("aggregate", ["marker"])
        with self.assertRaisesRegex(ValueError, "Private marker disclosed"):
            t.private_check("hidden marker", ["marker"])

    def test_reject_damaged_process_count(self):
        r = read(score.OUTPUT)
        r["runs"][0]["observed"]["worker"] += 1
        with self.assertRaisesRegex(ValueError, "Mismatched processes"):
            audit.audit_groups(read(t.PLAN), r)

    def test_reject_routing_and_trace_drift(self):
        r = read(score.OUTPUT)
        item = r["results"]["dpkg"]["complete"]["costs"]["assignment"][0]
        for k, v in (
            ("trace", ""),
            ("language", "en"),
            ("denied_steps", [0, 0, 0]),
            ("parity", 0),
            ("loads", 1),
        ):
            with self.subTest(field=k), self.assertRaises(ValueError):
                score.audit_call("assignment", 0, {**item, k: v})

    def test_reject_mismatched_origins(self):
        r = read(score.OUTPUT)
        r["runs"][1]["case"] = r["runs"][0]["case"]
        with self.assertRaisesRegex(ValueError, "Audit plan"):
            audit.audit_plan(read(t.PLAN), r)

    def test_tied_loss_is_not_superiority(self):
        metric = {"accepted": 50, "wrong": 1, "sources": 100, "loss": 50}
        result = score.gates({"first": metric, "other": metric})
        self.assertEqual(result, {"first": ["control"], "other": ["control"]})
        result = score.gates(
            {"first": metric, "other": dict(metric, loss=51, wrong=2, accepted=49)}
        )
        self.assertEqual(result["first"], [])
        self.assertEqual(
            set(result["other"]), {"loss", "precision", "coverage", "control"}
        )
