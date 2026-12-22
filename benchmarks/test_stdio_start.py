"""Audit the recorded refusal and both healthy starts without process injection."""

import copy
import json
import unittest

from check import HERE, LOCK, digest
from stdio_start import STAGES, check


class Startup(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((HERE / "results/stdio-start.json").read_bytes())

    def test_receipt_and_builds(self):
        self.assertEqual(self.report["protocol"], LOCK)
        for key, path in (
            ("adapter", "stdio_start.py"),
            ("injection", "stdio_observer/sitecustomize.py"),
            ("client", "isolation_probe.py"),
        ):
            self.assertEqual(self.report[key], digest(HERE / path))
        builds = self.report["builds"]
        check(builds)
        for stage in STAGES:
            receipt = json.loads((HERE / f"results/offline-{stage}.json").read_bytes())
            self.assertEqual(
                builds[stage]["wheel"], receipt["installation"]["candidate"]["wheel"]
            )
        self.assertNotEqual(*(builds[s]["wheel"] for s in STAGES))

    def test_wrong_failure_or_missing_recovery(self):
        for stage, case, change in (
            (STAGES[0], "denied", {"stage": "close"}),
            (STAGES[1], "denied", {"outcome": "timeout"}),
            (STAGES[1], "denied", {"safe_notice": False}),
            (STAGES[1], "denied", {"denied": 0}),
            (STAGES[1], "denied", {"cleanup": "terminated"}),
            (STAGES[1], "recovery", {"outcome": "timeout"}),
            (STAGES[0], "normal", {"returncode": 1}),
        ):
            with (
                self.subTest(stage=stage, case=case, change=change),
                self.assertRaises(ValueError),
            ):
                builds = copy.deepcopy(self.report["builds"])
                builds[stage]["commands"]["cli"][case].update(change)
                check(builds)
