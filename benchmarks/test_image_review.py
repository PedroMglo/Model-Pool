"""Audit public receipts and the consumer without the private archives."""

import asyncio
import json
import unittest

from additional_records import image_reviews
from check import HERE, LOCK, digest
from image_review import summary

from examples.review_budget import plan


def read(name):
    return json.loads((HERE / f"results/q07-{name}.json").read_text())


class ReviewTests(unittest.TestCase):
    def test_exact_display(self):
        before, after = read("answer-before"), read("answer-after")
        for report in (before, after):
            self.assertEqual(report["protocol"], LOCK)
            self.assertEqual(report["source"], digest(HERE / "results/q07-stdio.json"))
            self.assertEqual(report["adapter"], digest(HERE / "exact_answers.py"))
            self.assertEqual(report["projection"]["cases"], 4800)
            self.assertEqual(report["stdio"]["selection_verified"], 96)
        self.assertNotEqual(before["engine"], after["engine"])
        self.assertEqual(before["projection"]["changed_value"], 191)
        self.assertEqual(before["stdio"]["selection_exact"], 92)
        self.assertEqual(before["stdio"]["stats_abstained"], 96)
        self.assertEqual(after["projection"]["changed_value"], 0)
        for key in (
            "selection_exact",
            "selection_language",
            "stats_exact",
            "stats_language",
            "stats_verified",
        ):
            self.assertEqual(after["stdio"][key], 96)

    def test_disjoint_queues(self):
        data = read("image-review")
        self.assertEqual(summary(data["rows"]), data["summary"])
        records = list(image_reviews())
        self.assertEqual(len(records), 3)
        self.assertEqual(len({x.scope.partition for x in records}), 1)
        for x in records:
            self.assertEqual(x.cases, 50)
            self.assertIn("no_independent_evaluation", x.blockers())
            if x.scope.risk == "critical":
                self.assertEqual(x.decisions.verified, 50)
                self.assertEqual(x.decisions.traced, 50)
            else:
                self.assertIsNone(x.decisions.verified)
        with self.assertRaises(ValueError):
            summary(data["rows"][:-1])
        for change in (
            {"verified": 3},
            {"used": 10**8},
            {"denied": 0},
            {"greedy": 10**8},
            {"queue": data["rows"][1]["queue"]},
        ):
            with self.assertRaises(ValueError):
                summary([{**data["rows"][0], **change}, *data["rows"][1:]])

    def test_stop_before_selection(self):
        calls = []

        async def broken(tool, args):
            calls.append(tool)
            self.assertEqual(args["request"]["capabilities"], ["stats"])
            if tool == "preview":
                return {
                    "status": "preview",
                    "planning": {"graph": [{"capability": "integer_moments"}]},
                }
            return {
                "status": "ok",
                "result": {
                    "verification": {"method": "integer_moments", "verified": True}
                },
                "evidence": [
                    {"id": "a", "capability": "stats"},
                    {
                        "id": "b",
                        "capability": "integer_moments",
                        "depends_on": ["other"],
                    },
                ],
            }

        with self.assertRaisesRegex(ValueError, "Unlinked"):
            asyncio.run(plan(broken, [1], [1], 20, 1, {}))
        self.assertEqual(calls, ["preview", "analyze"])
        for bad in ([False], [-1], [1.0], [1000001], []):
            with self.assertRaises(ValueError):
                asyncio.run(plan(broken, bad, [1], 20, 1, {}))
        self.assertEqual(len(calls), 2)
