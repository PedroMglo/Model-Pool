"""Audit predeclared crossover, resource scopes and control identity offline."""

import math
import unittest

from check import HERE, LOCK, digest
from squad_context import read


class FusionContention(unittest.TestCase):
    def setUp(self):
        plan = HERE / "fusion-contention-plan.json"
        self.pin = read(plan)
        self.key = digest(plan)

    def test_comparison_population(self):
        pin = self.pin
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["prior"], digest(HERE / "results/hint.json"))
        self.assertEqual(
            pin["installation"], digest(HERE / "results/offline-parallelrank.json")
        )
        self.assertEqual(pin["order"], [False, True, True, False])
        self.assertEqual(pin["count"], 2371)
        for k, v in pin["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        for a, b in zip(*pin["arms"], strict=True):
            self.assertEqual(a["MODEL_POOL_NATIVE_SLOT"], "0")
            self.assertEqual({**a, "MODEL_POOL_NATIVE_SLOT": "1"}, b)
        a, b = pin["arms"][0]
        self.assertNotEqual(a["MODEL_POOL_CONSUMER"], b["MODEL_POOL_CONSUMER"])
        self.assertEqual(
            [a["MODEL_POOL_EXCLUDE"], b["MODEL_POOL_EXCLUDE"]], ["rerank", "embed"]
        )

    def test_receipt_and_savings(self):
        data = read(HERE / "results/fusion-contention.json")
        self.assertEqual(data["plan"], self.key)
        rows = data["runs"]
        self.assertEqual([r["native"] for r in rows], self.pin["order"])
        self.assertEqual(len({r["load"] for r in rows}), 1)
        blocks = math.ceil(self.pin["count"] / self.pin["batch"])
        for row in rows:
            self.assertEqual(len(set(row["engines"])), 2)
            self.assertEqual(row["denials"], 2)
            self.assertGreater(row["worker_peak_kib"], 0)
            self.assertLessEqual(row["seconds"], self.pin["seconds_per_run"])
            for name in ("fusion", "first", "embedding"):
                v = row[name]
                self.assertEqual(
                    v["n"], self.pin["count"] if name == "fusion" else blocks
                )
                self.assertTrue(0 < v["p50"] <= v["p95"] <= v["max"] <= row["seconds"])
        for left, right in ((0, 3), (1, 2)):
            self.assertEqual(rows[left]["engines"], rows[right]["engines"])
        self.assertNotEqual(rows[0]["engines"], rows[1]["engines"])
        for info, (a, b) in zip(data["pairs"], ((0, 1), (3, 2)), strict=True):
            self.assertEqual(
                info["seconds_saved"], rows[a]["seconds"] - rows[b]["seconds"]
            )
            self.assertEqual(
                info["first_p95_saved"],
                rows[a]["first"]["p95"] - rows[b]["first"]["p95"],
            )
            self.assertEqual(
                info["e5_p95_change"],
                rows[b]["embedding"]["p95"] - rows[a]["embedding"]["p95"],
            )
        self.assertEqual(
            data["signal"],
            all(
                s["seconds_saved"] > 0 and s["first_p95_saved"] > 0
                for s in data["pairs"]
            ),
        )
        self.assertFalse(data["promotion"])

    def test_process_memory_separate(self):
        data = read(HERE / "results/fusion-profile.json")
        self.assertEqual(data["plan"], self.key)
        self.assertEqual(data["adapter"], digest(HERE / "fusion_profile.py"))
        for k, n in (("fusion", 30), ("inspect", 5), ("embed", 5)):
            row = data[k]
            self.assertEqual(row["success_count"], n)
            self.assertEqual(row["sample_count"], n)
            self.assertNotIn("samples", row)
            self.assertGreater(row["caller_lifetime_peak_kib"], 0)
            self.assertTrue(0 < row["p50_wall_ns"] <= row["p95_wall_ns"])
            if k == "fusion":
                self.assertIsNone(row["max_worker_rss_mib"])
                self.assertIsNone(row["max_observed_worker_tree_kib"])
            else:
                self.assertGreater(row["max_observed_worker_tree_kib"], 0)
