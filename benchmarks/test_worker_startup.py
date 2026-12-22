"""Audit timing and parity without imposing machine-specific latency limits."""

import json
import unittest
from statistics import median

import worker_startup as worker
from check import HERE, digest


def read(name):
    return json.loads((HERE / "results" / (name + ".json")).read_text())


class Startup(unittest.TestCase):
    def test_isolated_costs(self):
        for stage in ("duo", "lean"):
            data = read(stage + "-startup")
            self.assertEqual(data["adapter"], digest(HERE / "seasonal_startup.py"))
            for k, group in data["results"].items():
                self.assertEqual(len(group), 6)
                for field in ("first_ms", "warm_ms"):
                    self.assertTrue(all(r[field] > 0 for r in group))
                    self.assertEqual(
                        median(r[field] for r in group), data["median"][k][field]
                    )
                if stage == "lean":
                    self.assertTrue(all(not r["imports"] for r in group))
        for mode, group in read("duo-startup")["results"].items():
            self.assertEqual(
                [r["forecast"] for r in group],
                [r["forecast"] for r in read("lean-startup")["results"][mode]],
            )

    def test_alternating_runs(self):
        data = read("worker-cost")
        self.assertEqual(worker.summarize(data["runs"]), data)
        for stage, r in zip(data["sequence"], data["runs"], strict=True):
            self.assertEqual(r["engine"], read(stage + "-startup")["engine"])
        self.assertEqual(data["replayed"], 800)
        self.assertEqual(sum(len(r["rows"]) for r in data["runs"]), 120)

    def test_reject_result_mismatch(self):
        rows = read("worker-cost")["runs"]
        rows[-1]["rows"][0]["result"] = "bad"
        with self.assertRaisesRegex(ValueError, "MCP result drift"):
            worker.summarize(rows)
