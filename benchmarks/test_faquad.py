"""Blind retrieval checks. These tests use aggregates and synthetic decisions."""

import json
import unittest

from additional_records import faquad_retrieval
from check import HERE, LOCK, digest
from faquad import FILES, PLAN
from faquad_score import measure, outcomes
from passage_trial import A, B
from peer_passages import choices
from peer_passages_score import BASE, CANDIDATE


class BlindRetrieval(unittest.TestCase):
    def test_absence_cannot_reward_an_abstention(self):
        top = {"adaptive": [1], A: [1], B: [1], "native": [0]}
        suggestions = choices(
            {"top": [1], "votes": [{A: 2, B: 2, "bm25": 1}, {A: 1, B: 1, "bm25": 2}]}
        )
        absent = outcomes(top, suggestions, None)
        self.assertNotIn("correct", absent.values())
        self.assertEqual(absent[BASE], "withheld")
        self.assertEqual(absent[CANDIDATE], "wrong")
        exact = outcomes(top, suggestions, 1)
        self.assertEqual(exact[CANDIDATE], "correct")
        report = measure([("doc", exact), ("doc", absent)])
        self.assertEqual(report["saved_cost_per_query"]["units"], 1)
        self.assertIsNone(report["saved_cost_per_query"]["interval"])
        self.assertEqual(report["methods"][CANDIDATE]["cost"]["10"], 10)
        self.assertEqual(report["methods"][BASE]["cost"]["10"], 2)
        self.assertFalse(report["checks"]["precision"])
        self.assertFalse(report["checks"]["cost"])

    def test_tied_rank_is_withheld(self):
        top = {"adaptive": [0, 1], A: [0, 1], B: [0]}
        suggestions = choices(
            {"top": [0, 1], "votes": [{A: 1.5, B: 1}, {A: 1.5, B: 2}]}
        )
        sample = outcomes(top, suggestions, 0)
        self.assertEqual(sample["adaptive"], "withheld")
        self.assertEqual(sample[A], "withheld")
        self.assertEqual(sample[CANDIDATE], "withheld")
        self.assertEqual(sample[B], "correct")

    def test_all_development_questions_in_joint_channel(self):
        pin = json.loads(PLAN.read_text())
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["files"], FILES)
        self.assertEqual(pin["previous"], digest(HERE / "results/peer-passages.json"))
        rows = list(faquad_retrieval())
        self.assertEqual({r.scope.language for r in rows}, {"pt-BR"})
        self.assertEqual(len(rows), 13)
        self.assertEqual({r.scope.channel for r in rows}, {"joint"})
        self.assertEqual({r.cases for r in rows}, {63})
        self.assertTrue(all(r.blockers() for r in rows))
        self.assertEqual({r.scope.partition for r in rows}, {pin["partition"]})

    def test_cost_and_consensus(self):
        report = json.loads((HERE / "results/faquad.json").read_text())
        n = report["all"]["n"]
        costs = report["engine_costs"]
        skipped = report["groups"]["consensus"]["n"]
        self.assertEqual(costs["native"]["loads"], 0)
        for arm in ("primary", "secondary"):
            self.assertEqual(costs[arm]["loads"], n)
        for arm in ("adaptive", "pt", "en", "cli"):
            self.assertEqual(costs[arm]["loads"], 2 * n - skipped)
        for arm, row in costs.items():
            self.assertLessEqual(row["max"], 120)
            self.assertLessEqual(row["peak_kib"], 3500 * 1024)
            if arm != "native":
                self.assertGreater(row["peak_kib"], 0)
        methods = report["all"]["methods"]
        self.assertEqual(methods[BASE]["correct"] + methods[BASE]["wrong"], skipped)
        self.assertEqual(methods["withhold"]["cost"]["10"], n)
        for method in methods.values():
            accepted = n - method["withheld"]
            self.assertEqual(method["coverage"], accepted / n)
            self.assertEqual(
                method["precision"], method["correct"] / accepted if accepted else None
            )
        self.assertFalse(report["promotion"])
