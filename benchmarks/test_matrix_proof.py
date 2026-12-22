import json
import unittest

from check import HERE, digest
from matrix_proof import PLAN, STEPS, cases, refusal
from matrix_report import VIEWS, checks, score

from examples.alarm_balance import CAPS, balance, inputs
from model_pool_mcp.qualification import seal


def fixture():
    expected = checks()
    evidence = []
    results = {}
    outcomes = {}
    for c in expected:
        p, v = c["proposal_id"], c["verification_id"]
        evidence.extend(
            [
                {"id": p, "capability": c["capability"]},
                {"id": v, "capability": c["method"], "depends_on": [p]},
            ]
        )
        outcomes[c["goal"]] = [p, v]
        results[c["goal"]] = {"verification": {"method": c["method"], "verified": True}}
    results["linear"].update(consistent=True, rational_values=["3", "3", "5"])
    results["constraints"].update(status="sat", witness=[3, 3, 5])
    return {
        "status": "ok",
        "execution": {
            "steps": CAPS,
            "steps_used": 4,
            "models_loaded": 0,
            "generative_calls": 0,
            "critical_checks": expected,
        },
        "result": results,
        "result_evidence": outcomes,
        "evidence": evidence,
    }


class MatrixProof(unittest.TestCase):
    def test_accounting(self):
        data = inputs(8, 6, 503, 100)
        self.assertEqual(balance(data, fixture()), (3, 3, 5))
        with self.assertRaises(ValueError):
            balance(inputs(8, 6, 504, 100), fixture())
        with self.assertRaises(ValueError):
            inputs(8, True, 503, 100)

    def test_proof_reuse_and_disagreement(self):
        for change in (
            lambda out: out["evidence"][3].update(depends_on=["e0"]),
            lambda out: out["result"]["linear"].update(rational_values=["3", "4", "5"]),
            lambda out: out["execution"]["critical_checks"][0].update(verified=1),
            lambda out: out["result"]["constraints"].update(witness=[3, 3, True]),
            lambda out: out.update(status="partial"),
        ):
            out = fixture()
            change(out)
            with self.assertRaises(ValueError):
                balance(inputs(8, 6, 503, 100), out)

    def test_abstention(self):
        out = {
            "status": "abstain",
            "error": {"code": "unverified"},
            "answer": "Request failed (unverified).",
            "execution": {"steps_used": 4, "models_loaded": 0, "generative_calls": 0},
            "failure_trace": {
                "code": "unverified",
                "charged_steps": list(STEPS),
                "worker_attempts": 2,
                "worker_errors": [],
            },
        }
        refusal(out, "unverified", STEPS)
        with self.assertRaises(ValueError):
            refusal({**out, "result": {}}, "unverified", STEPS)
        out["failure_trace"]["charged_steps"].pop()
        with self.assertRaises(ValueError):
            refusal(out, "unverified", STEPS)

    def test_aggregate(self):
        problems = cases()
        pin = json.loads(PLAN.read_text())
        rows = [
            {
                "case": i,
                "checks": seal(checks()),
                "cells": seal(cells),
                "seconds": 1,
                "traces": {k: {"ms": i + 1, "peak_kib": 10} for k in VIEWS},
            }
            for i, (_, _, cells) in enumerate(problems)
        ]
        self.assertEqual(score(rows, problems, pin)["durations"]["en"]["p95_ms"], 22)
        with self.assertRaises(ValueError):
            score(rows[:-1], problems, pin)
        rows[0]["traces"]["cli"]["ms"] = 30001
        with self.assertRaises(ValueError):
            score(rows, problems, pin)

    def test_public_report(self):
        report = json.loads((HERE / "results/matrix-proof.json").read_text())
        self.assertEqual(report["plan"], digest(PLAN))
        self.assertEqual(report["adapter"], digest(HERE / "matrix_report.py"))
        self.assertEqual(
            report["installation"], digest(HERE / "results/offline-matrixproof.json")
        )
        pin = json.loads(PLAN.read_text())
        self.assertEqual(pin["adapter"], digest(HERE / "matrix_proof.py"))
        for k, v in pin["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(pin["partition"], seal(cases()))
        self.assertFalse(report["promotion"])
        self.assertEqual(report["results"]["verified_decisions"], 184)
        self.assertEqual(len(report["receipts"]), 23)
