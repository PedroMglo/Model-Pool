"""Audit one-to-one M02 metrics and cluster comparisons without local image data."""

import unittest
from collections import Counter

from coco_score import area_bin, iou, match, metrics, score
from paired import interval, paired


class Detection(unittest.TestCase):
    def test_sizes_and_iou(self):
        self.assertEqual(area_bin(32**2), "medium")
        self.assertEqual(area_bin(96**2), "large")
        self.assertEqual(iou((0, 0, 20, 20), (10, 0, 10, 20)), 0.5)
        self.assertEqual(iou((0, 0, 20, 20), (23, 3, 10, 20)), 0)
        self.assertIsNone(metrics(Counter())["precision"])

    def test_match_unique(self):
        predictions = [
            {"score": s, "label": "x", "cxcywh": [0.5, 0.5, 1.0, 1.0]}
            for s in [0.5, 0.9]
        ]
        targets = [
            {
                "id": i,
                "label": name,
                "bbox": [0, 0, 100, 100],
                "iscrowd": int(i == 1),
                "area": 1000,
            }
            for i, name in enumerate(["x", "y"])
        ]
        events = list(match(predictions, targets, 100, 100))
        self.assertEqual(
            events,
            [
                ("tp", "x", "small", 0),
                ("fp", "x", "large", None),
                ("fn", "y", "small", 1),
            ],
        )
        predictions[0]["score"] = 0.49
        with self.assertRaises(ValueError):
            list(match(predictions, targets, 100, 100))

    def test_missing_counts_as_miss(self):
        data = {
            "categories": [{"name": "x", "id": 1}],
            "annotations": [
                {
                    "id": 5,
                    "image_id": 1,
                    "category_id": 1,
                    "bbox": [1, 1, 1, 1],
                    "area": 1,
                    "iscrowd": 0,
                }
            ],
        }
        report = score(
            {"1.jpg": {"width": 10, "height": 10, "sha256": "a"}},
            {"1.jpg": {"objects": []}},
            data,
        )
        self.assertEqual(report["micro"]["fn"], 1)
        self.assertIsNone(report["micro"]["precision"])
        self.assertEqual(report["micro"]["recall"], 0.0)
        self.assertIsNone(report["image_interval"])


class Clusters(unittest.TestCase):
    def test_grouped_comparison(self):
        self.assertIsNone(interval([("one", 0, 1), ("one", 1, 1)]))
        report = paired([("one", 0, 1), ("one", 1, 0), ("two", 0, 1)])
        self.assertEqual(report["interval"], [0, 1])
        self.assertEqual(report["improved"], 2)
        self.assertEqual(report["worse"], 1)
        self.assertAlmostEqual(report["delta"], 1 / 3)
        self.assertIsNone(paired([]))


class SealedDetection(unittest.TestCase):
    def test_accounting(self):
        import json

        from check import HERE, digest
        from coco_errors import SOURCE, analyze

        data = json.loads(SOURCE.read_text())
        audit = json.loads((HERE / "results/m02-errors.json").read_text())
        self.assertEqual(digest(SOURCE), audit["source"])
        self.assertEqual(digest(HERE / "coco_errors.py"), audit["adapter"])
        self.assertEqual(sum(data["statuses"].values()), 5000)
        self.assertEqual(data["traces"], data["statuses"]["ok"])
        self.assertEqual(data["timed"], 5000 - data["statuses"]["adapter_error"])
        self.assertEqual(data["unknown_loads"], 55)
        self.assertEqual(data["equal"], dict.fromkeys(("en", "pt", "cli"), 50))
        self.assertEqual(len(data["classes"]), 80)
        for dimension in ("classes", "sizes"):
            for name in ("tp", "fp", "fn"):
                self.assertEqual(
                    sum(r[name] for r in data[dimension].values()), data["micro"][name]
                )
        self.assertEqual(sum(audit["errors"].values()), data["micro"]["fp"])
        self.assertEqual(
            audit["suppressed"]["tp"] - data["micro"]["tp"],
            audit["gained_per_image"] - audit["lost_per_image"],
        )
        pred = {"label": "a", "score": 0.6, "cxcywh": [0.5, 0.5, 1, 1]}
        gt = {"id": 1, "label": "a", "bbox": [0, 0, 10, 10], "area": 100, "iscrowd": 0}
        causes, before, after = analyze(
            [pred, pred, dict(pred, label="b")], [gt], 10, 10
        )
        self.assertEqual(causes, {"duplicate": 1, "class": 1})
        self.assertEqual(before["fp"], 2)
        self.assertEqual(after["fp"], 1)
