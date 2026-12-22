"""Audit mixed-load queue receipts from public timing rows only."""

import json
import unittest

from check import HERE, LOCK, digest
from mixed_queue import BATCH, OWNERS, SCHEDULE, SECONDS, metrics, request
from saturation import fairness


class MixedQueue(unittest.TestCase):
    def test_completion_boundary(self):
        def row(end, cost):
            return {
                "end": end,
                "ok": bool(cost),
                "operation_ms": cost,
                "seconds": 1,
                "peak_kib": 2 * cost,
            }

        result = metrics([row(10, 300), row(11, 900), row(4, 100), row(6, 0)], 10, 8)
        self.assertEqual(result["served"], 2)
        self.assertEqual(result["drained"], 1)
        self.assertEqual(result["busy"], 1)
        self.assertEqual(result["longest_gap"], 6)
        self.assertEqual(result["operation_ms"], 400)
        self.assertEqual(result["p50_operation_ms"], 200)
        self.assertEqual(result["vectors"], 16)
        self.assertEqual(result["peak_kib"], 1800)

    def test_cost_crossover(self):
        self.assertEqual(SCHEDULE, [(0, 0), (1, 0), (1, 1), (0, 1)])
        self.assertEqual(OWNERS, [0, 0, 1])
        for i in range(len(OWNERS)):
            light = request(i, False)
            batch = request(i, True)
            self.assertEqual(light["policy"], batch["policy"])
            self.assertEqual(light["capabilities"], batch["capabilities"])
            self.assertEqual(len(light["inputs"]["texts"]), 1)
            texts = batch["inputs"]["texts"]
            self.assertEqual(len(set(texts)), 8)
            self.assertGreater(min(map(len, texts)), len(light["inputs"]["texts"][0]))

    def test_reconstruct_both_metrics(self):
        data = json.loads((HERE / "results/mixed-queue.json").read_text())
        self.assertEqual(data["lock"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "mixed_queue.py"))
        for k, v in data["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(data["duration"], SECONDS)
        self.assertEqual(data["deadline"], 20)
        self.assertEqual(data["queue_ms"], 15000)
        self.assertEqual(data["connections_per_consumer"], [2, 1])
        self.assertEqual(
            data["isolation"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        signatures = {}
        for (queue, heavy), run in zip(SCHEDULE, data["runs"], strict=True):
            self.assertEqual(run["per_consumer"], bool(queue))
            self.assertEqual(run["heavy"], heavy)
            self.assertEqual(run["engines"][0], run["engines"][1])
            self.assertNotEqual(run["engines"][0], run["engines"][2])
            self.assertEqual(
                signatures.setdefault(queue, run["engines"]), run["engines"]
            )
            self.assertEqual(run["model"], data["runs"][0]["model"])
            self.assertEqual(run["markers_disclosed"], 0)
            self.assertGreater(run["stderr_bytes"], 0)
            self.assertGreaterEqual(run["elapsed"], SECONDS)
            rows = [[], []]
            for owner, connection in zip(OWNERS, run["connections"], strict=True):
                prior = 0
                for r in connection:
                    self.assertLess(prior, SECONDS)
                    self.assertGreaterEqual(r["end"] - r["seconds"] + 1e-6, prior)
                    self.assertLess(r["seconds"], data["deadline"])
                    self.assertEqual(r["ok"], r["operation_ms"] > 0)
                    self.assertEqual(r["ok"], r["peak_kib"] > 0)
                    self.assertLessEqual(r["operation_ms"], 1000 * r["seconds"] + 1)
                    self.assertLessEqual(r["end"], run["elapsed"])
                    prior = r["end"]
                self.assertGreaterEqual(prior, SECONDS)
                rows[owner].extend(connection)
            for i, consumer in enumerate(run["consumers"]):
                size = BATCH if i == heavy else 1
                self.assertEqual(consumer, metrics(rows[i], SECONDS, size))
                self.assertGreater(consumer["served"], 0)
                self.assertEqual(consumer["vectors"], size * consumer["served"])
            for criterion, key in [
                ("requests", "served"),
                ("operation_ms", "operation_ms"),
            ]:
                self.assertEqual(
                    run[f"jain_{criterion}"],
                    fairness([c[key] for c in run["consumers"]]),
                )
        self.assertNotEqual(signatures[0], signatures[1])
