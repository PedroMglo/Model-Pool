"""Audit changing-load windows without models or a live server."""

import json
import unittest

import variable_queue as study
from check import HERE, LOCK, digest


class ChangingDemand(unittest.TestCase):
    def test_equal_offer_and_inversion(self):
        for first in (0, 1):
            sent = [[], []]
            for i, owner in enumerate(study.base.OWNERS):
                flags = study.loads(i, first)
                self.assertEqual(flags[0], owner == first)
                self.assertEqual(flags, list(reversed(study.loads(i, 1 - first))))
                sent[owner].extend(flags)
            for values in sent:
                self.assertEqual(len(values), 8)
                self.assertEqual(sum(values), 4)

    def test_failure_is_not_service(self):
        def row(end, ok):
            return {
                "ok": ok,
                "operation_ms": 500 if ok else 0,
                "peak_kib": 1 if ok else 0,
                "size": 8,
                "seconds": 0.5,
                "end": end,
            }

        a, b = study.summarize([[row(1, False)], [row(2, True)], [row(3, True)]])
        self.assertEqual((a["busy"], a["served"], a["vectors"]), (1, 1, 8))
        self.assertEqual(a["served_until_first_finish"], 1)
        self.assertEqual(b["served_until_first_finish"], 0)

    def test_receipt(self):
        plan = json.loads(study.PLAN.read_text())
        data = json.loads((HERE / "results/variable-queue.json").read_text())
        self.assertEqual(data["plan"], digest(study.PLAN))
        self.assertEqual(plan["lock"], LOCK)
        self.assertEqual(plan["adapter"], digest(HERE / "variable_queue.py"))
        self.assertEqual(
            plan["isolation"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        self.assertEqual(plan["owners"], [0, 0, 1])
        self.assertEqual(plan["order"], [[0, 0], [1, 0], [1, 1], [0, 1]])
        for name, value in plan["helpers"].items():
            self.assertEqual(value, digest(HERE / name))
        versions = {}
        for (queue, first), run in zip(plan["order"], data["runs"], strict=True):
            self.assertEqual(run["model"], plan["model"])
            self.assertEqual(run["per_consumer"], bool(queue))
            self.assertEqual(run["first_heavy"], first)
            self.assertEqual(run["engines"], versions.setdefault(queue, run["engines"]))
            self.assertEqual(run["engines"][0], run["engines"][1])
            self.assertNotEqual(run["engines"][0], run["engines"][2])
            self.assertEqual(run["serial_controls"], 6)
            self.assertEqual(run["markers_disclosed"], 0)
            self.assertGreater(run["stderr_bytes"], 0)
            streams = run["connections"]
            self.assertEqual(len(streams), 3)
            for i, stream in enumerate(streams):
                self.assertEqual(
                    [r["size"] for r in stream],
                    [plan["sizes"][h] for h in study.loads(i, first)],
                )
                prev = 0
                for r in stream:
                    self.assertLessEqual(prev, r["end"] - r["seconds"] + 1e-6)
                    self.assertLessEqual(r["end"], run["elapsed"])
                    self.assertEqual(r["ok"], r["operation_ms"] > 0)
                    self.assertEqual(r["ok"], r["peak_kib"] > 0)
                    self.assertLessEqual(r["operation_ms"], r["seconds"] * 1000 + 1)
                    prev = r["end"]
            self.assertEqual(run["consumers"], study.summarize(streams))
            for c in run["consumers"]:
                self.assertEqual(c["attempts"], 8)
                self.assertEqual(c["served"] + c["busy"], 8)
                self.assertGreater(c["served"], 0)
                self.assertEqual(c["deadline_overruns"], 0)
        self.assertNotEqual(versions[0], versions[1])
