"""Audit fairness claims from completion counts, excluding work drained at the end."""

import json
import unittest

from check import HERE, LOCK, digest
from saturation import describe, fairness


class Saturation(unittest.TestCase):
    def test_idle_deadlines(self):
        rows = [
            {"ok": False, "seconds": 1, "end": 1},
            {"ok": True, "seconds": 2, "end": 3},
            {"ok": True, "seconds": 5, "end": 8},
        ]
        data = describe(rows, 7)
        self.assertEqual(data["served"], 1)
        self.assertEqual(data["drained"], 1)
        self.assertEqual(data["longest_gap"], 4)
        self.assertEqual(data["p95"], 2)
        self.assertEqual(fairness([2, 2, 2]), 1)
        self.assertIsNone(fairness([0, 0, 0]))
        self.assertEqual(fairness([0, 0, 1]), 1 / 3)

    def check_run(self, mode, wait, queue):
        data = json.loads((HERE / f"results/pressure-{mode}.json").read_text())
        version = "initial" if mode == "control" else "ordered"
        self.assertEqual(
            data["adapter"], digest(HERE / f"archive/saturation_{version}.py.txt")
        )
        for k, v in data["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(data["lock"], LOCK)
        self.assertEqual(len(set(data["engines"])), 3)
        self.assertEqual(data["markers_disclosed"], 0)
        self.assertGreater(data["stderr_bytes"], 0)
        self.assertEqual(data["duration"], 300)
        self.assertGreaterEqual(data["elapsed"], 300)
        self.assertEqual(data["deadline"], 20)
        counts = []
        for policy, row in zip(data["admission"], data["clients"], strict=True):
            self.assertEqual(policy["wait_ms"], wait)
            self.assertEqual(policy.get("queue_ms", 0), queue)
            self.assertEqual(
                row["attempts"], row["served"] + row["drained"] + row["busy"]
            )
            self.assertGreater(row["served"], 0)
            self.assertLessEqual(row["p50"], row["p95"])
            self.assertLessEqual(row["p95"], row["longest_request"])
            self.assertLess(row["longest_request"], data["deadline"])
            self.assertLess(row["longest_gap"], data["duration"])
            counts.append(row["served"])
        self.assertEqual(len(counts), 3)
        self.assertAlmostEqual(fairness(counts), data["jain"])

    def test_one_second(self):
        self.check_run("control", 1000, 0)
        self.check_run("poll", 1000, 0)
        self.check_run("queue", 0, 1000)

    def test_longer_ordered_wait(self):
        self.check_run("extended", 0, 10000)
        data = json.loads((HERE / "results/pressure-extended.json").read_text())
        self.assertEqual([r["served"] for r in data["clients"]], [40, 40, 40])
        self.assertEqual(sum(r["busy"] for r in data["clients"]), 0)
        self.assertEqual(sum(r["drained"] for r in data["clients"]), 3)

    def check_scope(self, mode, enabled):
        data = json.loads((HERE / f"results/scope-{mode}.json").read_text())
        self.assertEqual(data["adapter"], digest(HERE / "saturation.py"))
        for k, v in data["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(data["lock"], LOCK)
        self.assertEqual(data["duration"], 300)
        self.assertGreaterEqual(data["elapsed"], 300)
        self.assertEqual(data["concurrency"], [2, 1])
        self.assertEqual(data["markers_disclosed"], 0)
        self.assertGreater(data["stderr_bytes"], 0)
        self.assertEqual(len(set(data["engines"])), 2)
        self.assertEqual(data["engines"][0], data["engines"][1])
        self.assertEqual(len(data["clients"]), 3)
        self.assertEqual(len(data["consumers"]), 2)
        for policy in data["admission"]:
            self.assertEqual(policy["queue_ms"], 15000)
            self.assertEqual(policy.get("queue_per_consumer", False), enabled)
        for field in ("attempts", "served", "busy", "drained"):
            first, second, third = (r[field] for r in data["clients"])
            self.assertEqual(data["consumers"][0][field], first + second)
            self.assertEqual(data["consumers"][1][field], third)
        for row in data["clients"]:
            self.assertLess(row["longest_request"], data["deadline"])
            self.assertEqual(
                row["attempts"], row["served"] + row["drained"] + row["busy"]
            )
        self.assertAlmostEqual(
            fairness([r["served"] for r in data["consumers"]]), data["consumer_jain"]
        )
        return data

    def test_initial_scope(self):
        self.check_scope("control", False)

    def test_consumers_with_multiple_connections(self):
        ordinary = self.check_scope("0", False)
        scoped = self.check_scope("1", True)
        self.assertEqual(ordinary["model"], scoped["model"])
        self.assertEqual([r["served"] for r in ordinary["consumers"]], [96, 47])
        self.assertEqual([r["served"] for r in scoped["consumers"]], [72, 72])
        self.assertEqual(scoped["consumer_jain"], 1)
        for report in (ordinary, scoped):
            self.assertEqual(sum(r["busy"] for r in report["clients"]), 0)
            self.assertEqual(sum(r["drained"] for r in report["clients"]), 3)
