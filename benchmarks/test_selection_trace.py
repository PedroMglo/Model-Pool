import json
import unittest

from check import HERE, digest
from selection_trace import CHECK, ORIGINAL, PLAN, TAIL, audit, first_gap, seal


class CriticalSelection(unittest.TestCase):
    def test_integer_gap(self):
        full = {
            "cases": 100,
            "verified": 100,
            "greedy_exact": 24,
            "mean_greedy_gap": 1.27,
        }
        rest = {"cases": 99, "verified": 99, "greedy_exact": 24, "gap_sum": 120.0}
        self.assertEqual(first_gap(full, rest), 7)
        for change in (
            {"verified": 98},
            {"gap_sum": 127},
            {"gap_sum": 120.5},
            {"gap_sum": 128},
            {"greedy_exact": 23},
        ):
            with self.assertRaises(ValueError):
                first_gap(full, {**rest, **change})

    def test_reconcile_history(self):
        full, tail, plan, report = [
            json.loads(f.read_text())
            for f in (ORIGINAL, TAIL, PLAN, HERE / "results/selection-trace.json")
        ]
        self.assertEqual(plan["history"], [digest(ORIGINAL), digest(TAIL)])
        self.assertEqual(report["plan"], digest(PLAN))
        self.assertEqual(plan["adapter"], digest(HERE / "selection_trace.py"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        gaps = [first_gap(row, tail["groups"][k]) for k, row in full["groups"].items()]
        self.assertEqual(len(gaps), 48)
        self.assertEqual(gaps.count(0), report["greedy_exact"])
        for k in ("verified", "preview", "denied"):
            self.assertEqual(report[k], 48)
        self.assertEqual(report["check"], CHECK)

    def test_invalid_receipts(self):
        row = ("sample", {"values": [4, 5], "weights": [2, 3], "capacity": 3}, 4, 1)
        idle = {"models_loaded": 0, "generative_calls": 0, "steps_used": 0}
        code = "verification_budget"
        record = {
            "case": seal("sample"),
            "seconds": 1,
            "preview": {
                "status": "preview",
                "planning": {"risk": "critical"},
                "execution": idle,
            },
            "denied": {
                "status": "abstain",
                "error": {"code": code},
                "execution": idle,
                "failure_trace": {
                    "code": code,
                    "charged_steps": [],
                    "worker_attempts": 0,
                },
            },
            "result": {
                "status": "ok",
                "execution": {
                    **idle,
                    "steps_used": 2,
                    "critical_checks": [CHECK.copy()],
                    "elapsed_ms": 200,
                    "peak_tree_rss_kib": 4096,
                },
                "result": {
                    "status": "OPTIMAL",
                    "selected": [1],
                    "total_value": 5,
                    "verification": {"verified": True, "method": "knapsack_dp"},
                },
                "result_evidence": {"optimize": ["e0", "e1"]},
                "evidence": [
                    {"id": "e0", "capability": "optimize_selection"},
                    {"id": "e1", "capability": "knapsack_dp", "depends_on": ["e0"]},
                ],
            },
        }
        self.assertEqual(audit(row, record), (200, 4096))
        for keys, v in (
            (("denied", "result"), {}),
            (("result", "execution", "critical_checks", 0, "verified"), 1),
            (("result", "result", "selected"), [0, 1]),
            (("result", "evidence", 1, "depends_on"), []),
            (("result", "execution", "models_loaded"), 1),
        ):
            changed = json.loads(json.dumps(record))
            obj = changed
            for key in keys[:-1]:
                obj = obj[key]
            obj[keys[-1]] = v
            with self.assertRaises(ValueError):
                audit(row, changed)
