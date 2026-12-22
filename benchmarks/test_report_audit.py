"""Report reconciliation uses only the aggregate, without the original series."""

import json
import unittest
from unittest.mock import patch

import additional_records as ledger
import report_audit as audit
from check import HERE


class ReportConsumer(unittest.TestCase):
    def test_population(self):
        rows = list(ledger.report_audit())
        self.assertEqual(len(rows), 4)
        counts = {}
        for r in rows:
            self.assertEqual(r.scope.split, "replay")
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertEqual(r.decisions.traced, r.cases)
            self.assertEqual(r.decisions.correct, r.cases)
            self.assertEqual(r.decisions.deterministic_model_calls, 0)
            self.assertEqual(r.decisions.exact_generation, 0)
            counts.setdefault(r.scope.capability, []).append(r.cases)
            if r.scope.capability == "solve_linear":
                self.assertEqual(r.scope.risk, "critical")
                self.assertEqual(r.decisions.verified, r.cases)
            else:
                self.assertEqual(r.scope.risk, "standard")
                self.assertIsNone(r.decisions.verified)
        self.assertEqual(sum(counts["solve_linear"]), 136)
        self.assertEqual(sum(counts["estimate_rate"]), 130)

    def test_accounting(self):
        for field in (
            "empty",
            "oversize",
            "max_cdf_error",
            "refusals",
            "traced",
            "parity",
        ):
            data = json.loads((HERE / "results/report-audit.json").read_text())
            g = data["origins"]["steel"]
            target = g if field in g else g["estimate_rate"]
            target[field] += 1
            with (
                self.subTest(field=field),
                patch.object(
                    ledger,
                    "read",
                    side_effect=[
                        data,
                        data["receipt"],
                        json.loads(audit.DATA.read_text()),
                    ],
                ),
                self.assertRaises(ValueError),
            ):
                list(ledger.report_audit())

    def test_system_has_independent_cell_reference(self):
        for _, _, price, _, n, events, r in audit.cases():
            values = [r[k] for k in ("tp", "fp", "fn", "tn")]
            inputs = audit.linear_inputs(n, events, r["tp"] + r["fp"], r["cost"], price)
            self.assertEqual(
                [
                    sum(x * y for x, y in zip(row, values, strict=True))
                    for row in inputs["matrix"]
                ],
                inputs["values"],
            )

    def test_non_counts_rejected_even_with_rational_certificate(self):
        for suspect in ("1/2", "-1", "1.0", "NaN"):
            with self.assertRaises(ValueError):
                audit.cells(
                    {
                        "rational_values": ["1", "0", suspect, "2"],
                        "verification": {
                            "verified": True,
                            "method": "rational_substitution",
                        },
                    }
                )

    def test_independent_quantiles(self):
        for x in (0.01, 0.2, 0.5, 0.9):
            self.assertAlmostEqual(audit.integer_beta_cdf(x, 4, 1), x**4)
            self.assertAlmostEqual(audit.integer_beta_cdf(x, 1, 7), 1 - (1 - x) ** 7)
            self.assertAlmostEqual(
                audit.integer_beta_cdf(x, 2, 2), 3 * x * x - 2 * x**3
            )
        out = {
            "alpha": 2,
            "beta": 1,
            "mean": 2 / 3,
            "interval_95": [0.025**0.5, 0.975**0.5],
        }
        self.assertLess(audit.verify_rate(out, 1, 0), 1e-12)
        out["interval_95"][1] = 0.95
        with self.assertRaisesRegex(ValueError, "Quantile mismatch"):
            audit.verify_rate(out, 1, 0)
