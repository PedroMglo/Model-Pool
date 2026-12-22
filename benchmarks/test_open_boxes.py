"""Check that suppression is an explicit, reversible consumer decision."""

import json
import unittest
from unittest.mock import patch

import additional_records
from box_replay import confidence
from check import HERE, digest
from open_box_score import summarize

from examples.box_review import review


def detection(label="cat", score=0.8):
    return {"label": label, "score": score, "cxcywh": [0.5, 0.5, 0.5, 0.5]}


class Overlap(unittest.TestCase):
    def test_positions_and_class(self):
        items = [
            detection(),
            detection("dog"),
            detection(score=0.9),
            detection(score=0.9),
        ]
        snapshot = json.dumps(items)
        result = review(items)
        self.assertEqual(result["kept"], [2, 1])
        self.assertEqual(
            result["review"],
            [
                {"position": 3, "overlaps": 2, "iou": 1},
                {"position": 0, "overlaps": 2, "iou": 1},
            ],
        )
        self.assertEqual(json.dumps(items), snapshot)

    def test_threshold(self):
        half = {**detection(), "cxcywh": [0.5, 0.5, 0.25, 0.5]}
        self.assertEqual(review([detection(), half])["review"][0]["iou"], 0.5)
        half["cxcywh"][2] = 0.249
        self.assertEqual(review([detection(), half])["kept"], [0, 1])

    def test_invalid(self):
        for item in [
            [],
            [{}],
            [detection("")],
            [detection(score=True)],
            [detection(score=float("nan"))],
            [detection()] * 101,
            [{**detection(), "cxcywh": [0, 0, 0, 1]}],
        ]:
            with self.assertRaises(ValueError):
                review(item)

    def test_annotation_filter_and_group(self):
        row = {
            "a": {
                "dimensions": [100, 100],
                "objects": [
                    detection(),
                    detection(),
                    detection("dog"),
                    detection("train"),
                ],
            }
        }
        truth = {
            "a": [
                {"id": 1, "label": "cat", "bbox": (0.25, 0.25, 0.5, 0.5), "iscrowd": 1}
            ]
        }
        negative = {"a": {"train"}}
        data = summarize(row, truth, negative, False)
        self.assertEqual(data["counts"]["ignored"], 1)
        self.assertEqual(data["raw"]["micro"]["tp"], 1)
        self.assertEqual(data["raw"]["micro"]["fp"], 2)
        self.assertEqual(data["filtered"]["micro"]["fp"], 1)
        other = summarize(row, truth, negative, True)
        self.assertEqual(other["counts"]["ignored"], 3)
        self.assertEqual(other["raw"]["micro"]["fp"], 1)
        self.assertEqual(other["counts"]["targets"], 0)

    def test_resample(self):
        self.assertIsNone(confidence([(0, 0, 0, 0)]))
        self.assertEqual(confidence([(2, 4, 2, 2)] * 2), [0.5, 0.5])

    def test_coco(self):
        data = json.loads((HERE / "results/box-replay.json").read_text())
        self.assertEqual(
            data["consumer"], digest(HERE.parent / "examples/box_review.py")
        )
        self.assertEqual(data["adapter"], digest(HERE / "box_replay.py"))
        self.assertEqual(data["previous"], digest(HERE / "results/m02-errors.json"))
        self.assertEqual(data["detector"], digest(HERE / "results/m02-detect.json"))
        sizes = data["by_size"]
        self.assertEqual(sizes["all"]["net_lost"], 587)
        for k in ("net_lost", "net_fp_removed"):
            self.assertEqual(
                sizes["all"][k],
                sum(sizes[group][k] for group in ("small", "medium", "large")),
            )

    def test_distinct_channels(self):
        raw, filtered = additional_records.open_boxes()
        self.assertEqual(raw.scope.split, "diagnostic")
        self.assertIn("no_independent_evaluation", raw.blockers())
        self.assertEqual(raw.scope.channel, "analyze")
        self.assertEqual(filtered.scope.channel, "joint")
        self.assertTrue(raw.resources.total_ms)
        self.assertIsNone(filtered.resources)
        self.assertIn("not_mcp", filtered.blockers())
        self.assertEqual(raw.scope.partition, filtered.scope.partition)

    def test_strict_failure_separate_from_replay(self):
        source = json.loads((HERE / "results/open-boxes.json").read_text())
        data = json.loads((HERE / "results/open-box-parity.json").read_text())
        self.assertEqual(data["adapter"], digest(HERE / "open_box_parity.py"))
        self.assertEqual(data["sealed"], source["sealed"])
        self.assertEqual(data["strict_original_matches"], source["strict_matches"])
        self.assertEqual(data["empty"], source["errors"]["empty_result"])
        self.assertEqual(data["code"], "empty_result")
        for key in ("analyze", "cli", "pt", "en"):
            status = "error" if key in ("analyze", "cli") else "abstain"
            self.assertEqual(data["replayed"][key], {status: data["empty"]})

    def test_drift(self):
        read = additional_records.read

        def tamper(path):
            result = read(path)
            if path.name == "open-boxes.json":
                result["all"]["filtered"]["by_size"]["small"]["tp"] += 1
            return result

        with (
            patch.object(additional_records, "read", tamper),
            self.assertRaisesRegex(ValueError, "Box strata"),
        ):
            list(additional_records.open_boxes())
