"""Audit the before and after intervention logs without requiring ONNX weights."""

import unittest

from additional_records import RESULTS, read
from check import HERE, LOCK, digest


class OwnerAudit(unittest.TestCase):
    def test_controlled_shutdown(self):
        rows = read(RESULTS / "worker-owner.json")
        old = read(RESULTS / "offline-codecname.json")["installation"]["candidate"][
            "wheel"
        ]
        new = read(RESULTS / "offline-workerowner.json")["installation"]["candidate"][
            "wheel"
        ]
        self.assertNotEqual(old, new)
        self.assertEqual([r["wheel"] for r in rows], [old, new, new, old, old, new])
        for r in rows:
            self.assertEqual(r["protocol"], LOCK)
            self.assertEqual(
                r["network"],
                {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
            )
            self.assertEqual(r["revision"], rows[0]["revision"])
            self.assertEqual(r["helpers"], rows[0]["helpers"])
            for name, value in r["helpers"].items():
                self.assertEqual(digest(HERE.parent / name), value)
            outcome = r["result"]
            self.assertGreater(outcome["worker_rss_kib"], 80 * 1024)
            self.assertTrue(1 <= outcome["sample_after_kill_seconds"] < 3)
            self.assertIs(outcome["worker_present"], r["wheel"] == old)
            self.assertIs(outcome["helper_present"], r["wheel"] == old)
            self.assertEqual(outcome["interrupted"], "unknown")
            self.assertEqual(outcome["other_session"], "preview")
            self.assertEqual(outcome["fresh_session"], "ok")
            self.assertEqual(outcome["sessions"], 2)
