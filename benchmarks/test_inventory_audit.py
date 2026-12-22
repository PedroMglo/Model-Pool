"""Audit critical table measurements without a wheel store or media."""

import json
import unittest
from unittest.mock import patch

from check import HERE


class AuditedTables(unittest.TestCase):
    def test_locked_totals_and_exact_recount(self):
        for name, n, total in [("wheel-inventory", 130, 30711), ("airport", 17, 86582)]:
            data = json.loads((HERE / f"results/{name}.json").read_text())
            self.assertEqual(data["receipt"]["entries"], total)
            self.assertEqual(data["completed"], n)
            self.assertEqual(data["verified_per_arm"], n)
            self.assertEqual(data["cli_equal"], n)
            self.assertEqual(data["controls_per_type"], n)
            self.assertEqual(
                data["receipt"], json.loads((HERE / f"{name}-plan.json").read_text())
            )
            self.assertLess(data["peak"], 1024 * 1024)
        self.assertEqual(data["country_groups"][0], 247)
        self.assertIn(39995, data["matched"][1:8])

    def test_cost_and_audit_tampering(self):
        import additional_records as adapters

        original = adapters.read

        def changed(path):
            data = original(path)
            if path.name == "wheel-inventory.json":
                data.pop("zero_observed")
                data["zero_observed"] = []
            return data

        def changed_cost(path):
            data = original(path)
            if path.name == "wheel-inventory-cases.json":
                data[0]["times"]["pt"] = 1000
            return data

        for modifier in [changed, changed_cost]:
            with (
                patch.object(adapters, "read", modifier),
                self.assertRaises(ValueError),
            ):
                list(adapters.audited_tables("wheel-inventory"))
        for key in ["wheel-inventory", "airport"]:
            rows = list(adapters.audited_tables(key))
            self.assertEqual(len(rows), 3)
            for row in rows:
                self.assertEqual(row.blockers(), [])
                self.assertEqual(row.decisions.verified, row.cases)
                self.assertEqual(row.scope.risk, "critical")
                self.assertGreater(row.summary()["ms_per_correct"], 0)
