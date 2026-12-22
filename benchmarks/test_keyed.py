"""Audit review decisions without requiring model weights or private rows."""

import copy
import unittest

import keyed_score as s
from check import HERE, LOCK, digest

k, t, b = s.k, s.t, s.b


class Review(unittest.TestCase):
    def setUp(self):
        self.keys = [["a", "b"], ["b", "a"]]
        self.q, self.a, self.z = [
            t.name(m, p, 0)
            for m, p in (("question", t.BASE), ("fields", t.BASE), ("fields", t.PEER))
        ]
        self.inputs = {
            self.q: {"links": [[0, 1], [1, 0]], "steps": 3, "loads": 2},
            self.a: {
                "links": [[0, 1]],
                "fields": [[j, 4 + j] for j in range(4)],
                "steps": 3,
                "loads": 2,
            },
            self.z: {
                "links": [[1, 0]],
                "fields": [[4 + j, j] for j in range(4)],
                "steps": 3,
                "loads": 2,
            },
        }
        self.row = {
            "steps": 7,
            "loads": 6,
            "seconds": 0.5,
            "controls": 0,
            "denials": 2,
            "links": [
                {
                    "source_index": 0,
                    "target_index": 1,
                    "heading_lines": [1, 6],
                    "support": 4,
                    "line_pairs": [[2, 7], [3, 8], [4, 9], [5, 10]],
                }
            ],
            "suggestions": [
                {
                    "source_index": 1,
                    "target_index": 0,
                    "heading_lines": [6, 1],
                    "support": 4,
                    "line_pairs": [[7, 2], [8, 3], [9, 4], [10, 5]],
                    "verified": False,
                }
            ],
            "reason": "reviewed",
            "proposed": 2,
        }

    def test_decisions(self):
        result = s.compare(self.keys, self.inputs, self.row)
        self.assertEqual(result["correct"], 1)
        self.assertEqual(result["true_suggestions"], 1)
        self.assertEqual(result["loss"], 1)
        self.assertEqual(result["with_review_loss"], 0)
        self.assertEqual(result["skipped_loads"], 0)

    def test_drift(self):
        for mode in ("field", "verified", "anchor", "cost"):
            row = copy.deepcopy(self.row)
            if mode == "field":
                row["suggestions"][0]["line_pairs"][0][1] += 1
            if mode == "verified":
                row["suggestions"][0]["verified"] = True
            if mode == "anchor":
                row["links"] += row.pop("suggestions")
            if mode == "cost":
                row["steps"] -= 1
            with self.assertRaises(ValueError):
                s.compare(self.keys, self.inputs, row)

    def test_suppressed(self):
        self.inputs[self.a].update(links=[], fields=[])
        self.row.update(
            steps=5,
            loads=4,
            reason="insufficient_alignment_support",
            links=[],
            suggestions=[],
        )
        result = s.compare(self.keys, self.inputs, self.row)
        self.assertEqual(result["skipped_loads"], 2)
        self.assertEqual(result["suppressed_true"], 1)
        self.assertEqual(result["accepted"], 0)

    def test_plan(self):
        pin = b.read(k.PLAN)
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["request"], k.ARGS)
        self.assertEqual(pin["cases"], 78)
        self.assertEqual(k.cost([range(260), range(260)]), (35, 26))
        for name, entry in pin["prior"].items():
            self.assertEqual(entry["report"], digest(HERE / f"results/{name}.json"))
        for name, sha in pin["helpers"].items():
            self.assertEqual(sha, digest(HERE / (name + ".py")))
