"""Audit the new external timeline consumer and both engine snapshots."""

import json
import unittest

from check import HERE, LOCK, digest
from timeline_constraints import PLAN, population

from model_pool_mcp.contracts import Request
from model_pool_mcp.qualification import seal


class Timeline(unittest.TestCase):
    def test_scope_and_certification(self):
        plan = json.loads(PLAN.read_text())
        trial = list(population())
        self.assertEqual(len(trial), 282)
        self.assertNotEqual(plan["original"]["engine"], plan["cycles"]["engine"])
        for arm, pin in plan.items():
            self.assertEqual(pin["protocol"], LOCK)
            self.assertEqual(pin["inputs"], seal(trial))
            for k, sha in pin["helpers"].items():
                self.assertEqual(digest(HERE / k), sha)
            report = json.loads((HERE / f"results/timeline-{arm}.json").read_text())
            self.assertEqual(report["plan"], digest(PLAN))
            if arm == "original":
                self.assertEqual(set(report["groups"]), {"ocw"})
                self.assertEqual(
                    report["groups"]["ocw"]["answers"], {"sat": 1, "unverified": 1}
                )
                self.assertIsNone(report["groups"]["ocw"]["peak"])
                continue
            self.assertEqual(set(report["groups"]), set(pin["groups"]))
            for name, row in report["groups"].items():
                n = pin["groups"][name]
                self.assertEqual(row["selected"], n)
                self.assertEqual(row["budget_abstentions"], n)
                self.assertEqual(row["parity"], 2)
                self.assertLess(row["max_case"], pin["case_seconds"])
                expected = (
                    {"unsat": 6}
                    if name == "replay"
                    else {"sat": n // 2, "unsat": n // 2}
                )
                self.assertEqual(row["answers"], expected)

    def test_recenter_preserves_every_tick(self):
        clips = json.loads((HERE / "ocw-packets.json").read_text())["clips"]
        durations = [round(x["duration"] * 1000000) for x in clips]
        starts = [sum(durations[:i]) - i * 120000000 for i in range(len(clips))]
        for group, data, expected in population():
            Request(inputs=data, capabilities=["check_constraints"])
            if group == "ocw":
                residuals = [
                    b - sum(a * x for a, x in zip(row, starts, strict=True))
                    for row, b in zip(data["matrix"], data["values"], strict=True)
                ]
                self.assertEqual(residuals[:-1], [0] * len(clips))
                self.assertEqual(residuals[-1], 0 if expected == "sat" else -1)
