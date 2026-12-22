"""Cross-check refusal timing and byte-for-byte reconstruction."""

import json
import tempfile
import unittest
from pathlib import Path

from check import HERE, digest
from request_clock import PLAN, REPORT, audit
from verified_rebuild import BUILDER, confirm


class DispatchTimes(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(REPORT.read_bytes())

    def test_receipt(self):
        audit(self.data)
        pin = json.loads(PLAN.read_bytes())
        self.assertEqual(pin["adapter"], digest(HERE / "request_clock.py"))
        for k, v in pin["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        for build, d in self.data.items():
            offline = json.loads((HERE / f"results/offline-{build}.json").read_bytes())
            self.assertEqual(
                pin["wheels"][build], offline["installation"]["candidate"]["wheel"]
            )
            self.assertEqual(d["plan"], digest(PLAN))
            observed = sum(
                r["elapsed_ms"] is not None
                for rows in d["rows"].values()
                for r in rows.values()
            )
            self.assertEqual(observed, 20 if build == "requestclock" else 4)

    def test_missing_and_impossible_times(self):
        row = self.data["requestclock"]["rows"]["busy"]["pt"]
        for invalid in [None, True, 0, 1299, row["caller_ms"] + 2]:
            row["elapsed_ms"] = invalid
            with self.assertRaises(ValueError):
                audit(self.data)

    def test_refusal_cannot_gain_an_uncharged_step(self):
        self.data["requestclock"]["rows"]["revoked"]["cli"]["steps"] = 1
        with self.assertRaises(ValueError):
            audit(self.data)

    def test_no_missing_interface(self):
        del self.data["keyset"]["rows"]["timeout"]["en"]
        with self.assertRaises(ValueError):
            audit(self.data)


class VerifiedRebuild(unittest.TestCase):
    def test_tested_wheel_is_the_anchor(self):
        receipt = json.loads(
            (HERE / "results/verified-rebuild-requestclock.json").read_bytes()
        )
        self.assertEqual(receipt["guard"], digest(HERE / "verified_rebuild.py"))
        self.assertEqual(receipt["build_umask"], "022")
        build = json.loads((HERE / "results/rebuilt-requestclock.json").read_bytes())
        self.assertEqual(receipt["rebuild"], build)
        self.assertEqual(build["adapter"], digest(BUILDER))
        self.assertEqual(build["wheels"], [build["tested"]] * 2)

    def test_two_matching_builds_may_both_be_wrong(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "staged.whl"
            copy.write_bytes(b"modified")
            tested = digest(BUILDER)
            receipt = {
                "protocol": json.loads(PLAN.read_bytes())["protocol"],
                "adapter": tested,
                "tested": tested,
                "wheels": [digest(copy)] * 2,
                "seeds": [1, 2],
            }
            with self.assertRaises(ValueError):
                confirm(receipt, tested, copy)
            receipt["wheels"] = [tested, tested]
            with self.assertRaises(ValueError):
                confirm(receipt, tested, copy)
