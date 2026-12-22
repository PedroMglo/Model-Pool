"""Passage ranking reconciliation without model weights or source text."""

import json
import unittest
from itertools import permutations

import passage_bound
from check import HERE, LOCK, digest
from passage_review import compare, plan
from passage_score import LEX, A, B, leaders, reconcile

from examples.passage_review import shortlist


def fixture(stop):
    rows = [{A: i + 1, B: 8 - i} for i in range(8)]
    if stop:
        rows[0][LEX] = 1
    arms = {
        "native": [],
        "primary": [A],
        "secondary": [B],
        "adaptive": [A] if stop else [A, B],
    }
    replies = {}
    for arm, models in arms.items():
        top = leaders(rows, [LEX, *models])
        replies[arm] = {
            "preview": {
                "encoder_order": [A, B] if arm == "adaptive" else models,
                "native": "bm25" if stop else "none",
                "may_stop_on_consensus": stop and arm == "adaptive",
                "insufficient_evidence": arm == "native" and not stop,
            },
            "models": models,
            "steps": len(models) + 1,
            "status": "ok" if top else "abstain",
            "code": None if top else "insufficient_evidence",
            "top": top,
            "skipped": {B: "consensus"} if arm == "adaptive" and stop else {},
            "votes": [
                {k: v for k, v in row.items() if k == LEX or k in models}
                for row in rows
            ]
            if top
            else [],
        }
    return replies


class Passage(unittest.TestCase):
    def test_bound_for_every_order_in_small_lists(self):
        certified = 0
        for size in range(2, 6):
            for matched in range(size + 1):
                votes = [
                    {A: i + 1, **({LEX: i + 1} if i < matched else {})}
                    for i in range(size)
                ]
                first = passage_bound.stable_first(votes)
                if first is None:
                    continue
                certified += 1
                for order in permutations(range(1, size + 1)):
                    full = [
                        {**v, B: rank} for v, rank in zip(votes, order, strict=True)
                    ]
                    self.assertEqual(leaders(full, [LEX, A, B]), [first])
        self.assertGreater(certified, 0)
        self.assertIsNone(passage_bound.stable_first([{A: 1}, {A: 2}]))
        for bad in ([{A: 1}, {}], [{A: 1}, {A: 2, B: 1}], [{A: True}, {A: 2}]):
            with self.assertRaises(ValueError):
                passage_bound.stable_first(bad)

    def test_bound_receipt(self):
        pin = HERE / "passage-bound-plan.json"
        self.assertEqual(passage_bound.plan(), json.loads(pin.read_text()))
        path = HERE / "results/passage.json"
        report = json.loads(path.read_text())
        bound = json.loads((HERE / "results/passage-bound.json").read_text())
        self.assertEqual(bound["plan"], digest(pin))
        self.assertEqual(bound["source"], digest(path))
        self.assertFalse(bound["promotion"])
        self.assertEqual(set(bound["results"]), {"eng", "por"})
        for lang, cells in bound["results"].items():
            trial = report["results"][lang]
            self.assertEqual(sum(r["n"] for r in cells.values()), trial["n"])
            self.assertEqual(sum(r["violations"] for r in cells.values()), 0)
            for arm in ("full", "adaptive"):
                self.assertEqual(
                    sum(r[arm + "_hits"] for r in cells.values()),
                    trial["methods"][arm]["hits"],
                )

    def test_selective_consumer(self):
        self.assertEqual(shortlist([0], [{"a": 1, "b": 1}, {"c": 1}]), 0)
        self.assertIsNone(
            shortlist([0], [{"a": 1, "b": 1}, {"c": 1}], rule="unanimous")
        )
        self.assertIsNone(shortlist([0], [{"a": 1, "b": 1.5}, {"b": 1.5}]))
        self.assertIsNone(shortlist([0, 1], [{"a": 1, "b": 1}, {"c": 1}]))
        self.assertIsNone(shortlist([], []))
        for top, rows in (
            ([True], [{"a": 1}]),
            ([1], [{"a": 1}]),
            ([0], [{"a": True}]),
            ([0], [{"a": 1}, {"a": 1}]),
        ):
            with self.assertRaises(ValueError):
                shortlist(top, rows)
        sample = [(1, {"top": [0], "votes": [{"a": 1}, {"b": 1}]})]
        result = compare(sample, plan())
        self.assertEqual(result["unique"]["cost"]["10"], 10)
        self.assertEqual(result["supported"]["cost"]["10"], 1)
        self.assertIsNone(result["supported"]["precision"])

    def test_review_receipts(self):
        pin = HERE / "passage-review-plan.json"
        self.assertEqual(plan(), json.loads(pin.read_text()))
        path = HERE / "results/passage.json"
        report = json.loads(path.read_text())
        review = json.loads((HERE / "results/passage-review.json").read_text())
        self.assertEqual(review["plan"], digest(pin))
        self.assertEqual(review["source"], digest(path))
        self.assertFalse(review["promotion"])
        self.assertFalse(report["promotion"])
        self.assertEqual(set(review["results"]), {"eng", "por"})
        for lang, rows in review["results"].items():
            trial = report["results"][lang]
            self.assertEqual(trial["n"], 48)
            self.assertEqual(
                rows["unique"]["correct"], trial["methods"]["adaptive"]["hits"]
            )
            self.assertEqual(
                rows["unique"]["coverage"], trial["methods"]["adaptive"]["coverage"]
            )
            unique, supported, unanimous = (rows[k] for k in plan()["rules"])
            for field in ("correct", "wrong", "coverage"):
                self.assertGreaterEqual(unique[field], supported[field])
                self.assertGreaterEqual(supported[field], unanimous[field])
            for row in rows.values():
                self.assertEqual(row["correct"] + row["wrong"] + row["withheld"], 48)
                self.assertEqual(
                    row["cost"],
                    {
                        str(w): w * row["wrong"] + row["withheld"]
                        for w in plan()["false_costs"]
                    },
                )
            for name, stats in trial["adaptive_vs"].items():
                self.assertEqual(
                    sum(
                        stats[k]
                        for k in ("both_wrong", "both_correct", "improved", "worse")
                    ),
                    48,
                )
                self.assertEqual(
                    stats["both_correct"] + stats["improved"], rows["unique"]["correct"]
                )
                self.assertEqual(
                    stats["both_correct"] + stats["worse"],
                    trial["methods"][name]["hits"],
                )

    def test_paired_protocol(self):
        pin = json.loads((HERE / "passage-plan.json").read_text())
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["pairs"], 48)
        for path, sha in pin["helpers"].items():
            self.assertEqual(digest(HERE / path), sha)

    def test_no_vote_and_symmetric_tie(self):
        stop, methods = reconcile(fixture(False))
        self.assertFalse(stop)
        self.assertEqual(methods["native"], [])
        self.assertEqual(methods[A], [0])
        self.assertEqual(methods[B], [7])
        self.assertEqual(methods["full"], [0, 7])
        self.assertEqual(methods["adaptive"], [0, 7])

    def test_stop_and_counterfactual(self):
        replies = fixture(True)
        stop, methods = reconcile(replies)
        self.assertTrue(stop)
        self.assertEqual(methods["adaptive"], [0])
        self.assertEqual(methods["full"], [0])
        self.assertEqual(methods["semantic_pair"], [0, 7])
        replies["adaptive"]["skipped"] = {}
        with self.assertRaises(ValueError):
            reconcile(replies)

    def test_data_drift(self):
        for change in ({"models": [B]}, {"votes": []}, {"steps": 2}, {"top": [0]}):
            replies = fixture(False)
            replies["adaptive"].update(change)
            with self.assertRaises(ValueError):
                reconcile(replies)
