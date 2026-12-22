"""Offline reconciliation of RC tests, provider choices and load observations."""

import unittest
from unittest.mock import patch

import candidate_audit as audit


class Standalone(unittest.TestCase):
    def test_candidate(self):
        audit.matrix()

    def test_recovery(self):
        audit.recovery()

    def test_pressure(self):
        self.assertEqual(audit.pressure(), [16, 7, 8, 17])

    def test_version_drift(self):
        read = audit.read

        def drift(name):
            result = read(name)
            if name == "ci312-060rc1.json":
                result["installation"]["stdio"]["engine"] = "0.5.1"
            return result

        with (
            patch.object(audit, "read", side_effect=drift),
            self.assertRaisesRegex(ValueError, "Reduced matrix"),
        ):
            audit.matrix()
