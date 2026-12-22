"""Verify archived local results separately from the active interpreter."""

import json
import unittest

from check import HERE, LOCK, digest


class Matrix(unittest.TestCase):
    def test_rebuilt_payload(self):
        root = HERE / "results"
        report = root / "offline-adaptive.json"
        original = json.loads(report.read_text())["installation"]["candidate"]
        built = json.loads((root / "rebuilt-adaptive.json").read_text())
        self.assertEqual(built["protocol"], LOCK)
        self.assertEqual(built["adapter"], digest(HERE / "rebuild_wheel.py"))
        for name, value in built["helpers"].items():
            self.assertEqual(digest(HERE / name), value)
        self.assertEqual(built["installation"], digest(report))
        self.assertEqual(built["tested"], original["wheel"])
        self.assertEqual(built["entries"], 51)
        self.assertRegex(built["payload"], r"^[0-9a-f]{64}$")
        self.assertEqual(len(built["wheels"]), 2)
        self.assertEqual(len(set(built["wheels"])), 1)
        self.assertEqual(len(set(built["seeds"])), 2)
        self.assertEqual(built["epoch"], 1797638400)
        self.assertEqual(
            built["isolation"], json.loads(report.read_text())["before_and_after"]
        )

    def test_consistent_local_wheels(self):
        self.check_reports("discovery", "")
        self.check_reports("formula", "-formula")
        self.check_reports("verifiedlayout", "-verifiedlayout")
        self.check_reports("cascade", "-cascade")
        self.check_reports("assignment", "-assignment")
        self.check_reports("energy", "-energy")
        self.check_reports("brier", "-brier")
        self.check_reports("invoice", "-invoice")
        self.check_reports("adaptive", "-adaptive")
        self.check_reports("adaptive", "-distractors")

    def check_reports(self, version, suffix):
        root = HERE / "results"
        full = json.loads((root / f"offline-{version}.json").read_text())[
            "installation"
        ]
        for minor in (11, 12, 13):
            row = json.loads((root / f"ci3{minor}{suffix}.json").read_text())
            self.assertTrue(row["python"].startswith(f"3.{minor}."))
            self.assertEqual(row["protocol"], LOCK)
            self.assertEqual(row["adapter"], digest(HERE / "ci_matrix.py"))
            self.assertEqual(row["wheel_probe"], digest(HERE / "wheel_probe.py"))
            self.assertEqual(row["stdio"], digest(root / "stdio-051.json"))
            self.assertEqual(row["wheel"], full["candidate"]["wheel"])
            self.assertEqual(
                row["isolation"],
                {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
            )
            self.assertEqual(dict(row["packages"])["model-pool-mcp"], "0.5.1")
            tests = row["suites"]["tests"]
            self.assertEqual(tests["ran"], full["tests"])
            self.assertEqual(len(tests["skipped"]), 7)
            expected = {
                "cascade": 201,
                "assignment": 211,
                "energy": 219,
                "brier": 220,
                "invoice": 256,
                "adaptive": 278 if suffix == "-distractors" else 266,
            }
            if version in expected:
                self.assertEqual(
                    row["suites"]["benchmarks"]["passed"],
                    expected[version],
                )
                self.assertEqual(row["suites"]["benchmarks"]["skipped"], [])
            for suite in row["suites"].values():
                self.assertEqual(suite["passed"] + len(suite["skipped"]), suite["ran"])
                self.assertGreater(suite["passed"], 0)
