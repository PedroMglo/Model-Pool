"""Verify causality, rational cost comparisons and the published totals."""

import json
import unittest
from pathlib import Path

import peak_replay as replay
from check import HERE, LOCK, digest


class PeakReplay(unittest.TestCase):
    def test_past_only(self):
        history = [(slot, 0, 2) for slot in range(0, 16, 4)]
        self.assertEqual(replay.votes(history, 16, 0, 1, 1)["phase_rate"], (4, 4))
        self.assertEqual(replay.votes(history, 17, 0, 1, 1)["phase_rate"], (0, 1))
        self.assertEqual(replay.votes(history, 116, 0, 1, 1)["residual"], (0, 1))
        with self.assertRaises(ValueError):
            replay.votes(history, 12, 0, 1, 1)
        with self.assertRaises(ValueError):
            replay.replay([(2, 1, 1, 1, 2), (2, 1, 1, 2, 2)])
        self.assertFalse(replay.decision((1, 6), 5))
        self.assertTrue(replay.decision((1, 6), 6))

    def test_population_and_costs(self):
        doc = json.loads((HERE / "results/peak-replay.json").read_text())
        self.assertEqual(doc["protocol"], LOCK)
        self.assertEqual(doc["adapter"], digest(Path(replay.__file__)))
        for k, r in doc["results"].items():
            file = f"q01-{k}.json"
            path = HERE / "results" / file
            self.assertEqual(digest(path), doc["sources"][file])
            base = json.loads(path.read_text())["pooled"]
            self.assertEqual(r["n"], base["n"])
            for cost, methods in r["pooled"].items():
                self.assertEqual(set(methods), set(replay.POLICIES))
                for key, m in methods.items():
                    self.assertEqual(m["cost"], m["fp"] + int(cost) * m["fn"])
                    self.assertEqual(m["tp"] + m["fn"], base["excess"])
                    self.assertEqual(m["tn"] + m["fp"], base["n"] - base["excess"])
                    for field, value in m.items():
                        self.assertEqual(
                            sum(
                                row["costs"][cost][key][field]
                                for row in r["groups"].values()
                            ),
                            value,
                        )
                for key in ("point", "band"):
                    self.assertEqual(
                        methods[key]["cost"],
                        base["methods"]["phase_peak"][key]["cost"][cost],
                    )
