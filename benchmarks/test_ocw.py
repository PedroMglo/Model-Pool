"""Checks for the independent lecture supplement without using the recording."""

import json
import unittest

from check import HERE, LOCK, digest
from ocw import MANIFEST, PLAN
from ocw_score import cues, distance, retrieve


class Lecture(unittest.TestCase):
    def test_packet_inventory(self):
        plan = json.loads(PLAN.read_text())
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["adapter"], digest(HERE / "ocw.py"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(plan["manifest"], digest(MANIFEST))
        data = json.loads(MANIFEST.read_text())
        self.assertEqual(data["adapter"], digest(HERE / "ocw_packets.py"))
        self.assertEqual(len(data["clips"]), 22)
        self.assertEqual(data["totals"], {"a": 121215, "v": 77498})
        for track in ("a", "v"):
            self.assertEqual(
                sum(r[track]["packets"] for r in data["clips"]), data["totals"][track]
            )
            self.assertLess(max(r[track]["drift"] for r in data["clips"]), 0.00001)
        for row in data["clips"]:
            self.assertLess(abs(row["a"]["offset"] - row["v"]["offset"]), 0.001)
            self.assertLessEqual(row["duration"], 300)

    def test_clock_and_ranking(self):
        raw = "WEBVTT\n\n1\n00:01:13.050 --> 00:01:18.200\nOne blue\nboat\n\n02:10.000 --> 02:12.000\nTwo"
        self.assertEqual(list(cues(raw)), [(73.05, "One blue\nboat"), (130, "Two")])
        self.assertEqual(distance(["olive", "tree"], ["apple", "tree", "today"]), 2)
        r = retrieve(
            {1: "boat", 0: "absent"},
            {"speech": ["red", "blue boat"], "ocr": ["red", ""]},
        )
        self.assertEqual(r["speech"]["hit1"], 1)
        self.assertEqual(r["ocr"]["ranked"], 0)
        self.assertIsNone(r["ocr"]["mae_seconds"])
        self.assertEqual(r["ocr"]["fusion_gained"], 1)
        self.assertEqual(r["fusion"]["ranked"], 1)

    def test_scored_lecture(self):
        path = HERE / "results/ocw.json"
        report = json.loads(path.read_text())
        extra = json.loads((HERE / "results/ocw-losses.json").read_text())
        self.assertEqual(extra["source"], digest(path))
        self.assertEqual(extra["adapter"], digest(HERE / "lecture_losses.py"))
        self.assertEqual(report["receipt"], json.loads(PLAN.read_text()))
        self.assertEqual(report["reference_words"], 6701)
        self.assertEqual(report["captions"], 887)
        self.assertEqual(report["queries"], 86)
        self.assertEqual(report["bins"], 87)
        for mode, samples, hits, losses in [
            ("adaptive", 327, 19, 35),
            ("uniform", 528, 17, 36),
        ]:
            row = report["methods"][mode]
            self.assertEqual(row["traced"], 22)
            self.assertEqual(row["audit"], [[True] * 3] * 2)
            self.assertEqual(row["capped"], 0)
            self.assertEqual(row["edits"], 723)
            self.assertEqual(row["samples"], samples)
            review = extra["methods"][mode]
            scores = row["retrieval"]
            self.assertEqual(scores["speech"]["hit1"], 50)
            self.assertEqual(scores["fusion"]["hit1"], hits)
            self.assertEqual(review["losses"], losses)
            self.assertEqual(review["winner_both_votes"], losses)
            self.assertEqual(hits, 50 - losses + review["gains"])
            self.assertEqual(
                scores["fusion"]["hit5"],
                scores["speech"]["hit5"]
                - review["lost_at_five"]
                + review["gained_at_five"],
            )
