"""Audit denominators and unknown costs with no installed models or raw data."""

import csv
import io
import unittest

import ledger
import readiness
from check import HERE


class Coverage(unittest.TestCase):
    def test_published_direct(self):
        rows = ledger.build()
        data = readiness.decision_csv(rows)
        self.assertEqual(data, (HERE / "results/decision-coverage.csv").read_text())
        output = list(csv.DictReader(io.StringIO(data)))
        direct = {r.key: r for r in rows if r.scope.channel in ("ask", "analyze")}
        self.assertEqual([r["id"] for r in output], sorted(direct))
        for cells in output:
            row = direct[cells["id"]]
            self.assertEqual(cells["domain"], row.scope.domain)
            self.assertEqual(cells["difficulty"], row.scope.difficulty)
            self.assertEqual(cells["risk"], row.scope.risk)
            self.assertEqual(cells["language"], row.scope.language)
            self.assertEqual(cells["blockers"].split(), row.blockers())
            self.assertEqual(int(cells["unmeasured"]) + row.cases, row.scope.eligible)
            self.assertAlmostEqual(
                float(cells["eligibility"]), row.scope.eligible / row.scope.universe
            )
            if row.decisions:
                exact = row.decisions.correct
                accepted = int(cells["accepted"])
                self.assertEqual(int(cells["correct"]), exact)
                self.assertEqual(
                    accepted + int(cells["remaining"]) + int(cells["failures"]),
                    row.cases,
                )
                self.assertAlmostEqual(
                    float(cells["coverage"]), accepted / row.scope.eligible
                )
                if accepted:
                    self.assertAlmostEqual(float(cells["precision"]), exact / accepted)
                else:
                    self.assertEqual(cells["precision"], "")
                if exact and cells["total_ms"]:
                    self.assertAlmostEqual(
                        float(cells["ms_per_correct"]), float(cells["total_ms"]) / exact
                    )
                else:
                    self.assertEqual(cells["ms_per_correct"], "")
            else:
                for key in (
                    "accepted",
                    "precision",
                    "coverage",
                    "failures",
                    "remaining",
                    "verified",
                    "leaks",
                ):
                    self.assertEqual(cells[key], "")
            if not row.resources or row.resources.total_ms is None:
                self.assertEqual(cells["total_ms"], "")

    def test_incomplete_measurement(self):
        row = next(ledger.invoice_examples())
        subset = row.model_copy(
            update={
                "scope": row.scope.model_copy(update={"eligible": 40, "universe": 50})
            }
        )
        (cells,) = csv.DictReader(io.StringIO(readiness.decision_csv([subset])))
        self.assertEqual(cells["unmeasured"], "9")
        self.assertEqual(cells["remaining"], "1")
        self.assertEqual(cells["failures"], "17")
        self.assertEqual(float(cells["coverage"]), 13 / 40)
        self.assertEqual(float(cells["eligibility"]), 40 / 50)
        self.assertEqual(cells["precision"], "1.0")
        self.assertIn("incomplete", cells["blockers"])
