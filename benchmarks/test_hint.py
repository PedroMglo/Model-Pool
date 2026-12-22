"""Audit small-category policy, paired evidence and measured ceilings."""

import unittest
from unittest.mock import patch

from additional_records import RESULTS, service_requests
from check import HERE, digest
from clinc_transfer import group
from squad_context import read

from examples.sparse_vote import SparseVote
from model_pool_mcp.open_set import open_set


class SparseBallot(unittest.TestCase):
    def test_complete_prefix_required(self):
        voter = SparseVote(list("abcdef"), [1, 1, 1, 2, 2, 2])
        self.assertEqual(voter.agreement([0, 2, 1, 3], [2, 1, 0, 4]), 1)
        for right in ([], [1, 2], [0, 2, 4, 1], [3, 4, 5]):
            self.assertIsNone(voter.agreement([2, 0, 1], right))
        for right in ([True, 2, 1], [1, 1, 2], [-1], [6]):
            with self.assertRaises(ValueError):
                voter.agreement([], right)

    def test_distinct_uncontested(self):
        voter = SparseVote(
            ["alpha", " Beta ", " BETA", "g", " G", "c"], [0, 0, 0, 0, 1, 0]
        )
        self.assertEqual(voter.support[0], 3)
        self.assertEqual(voter.agreement([0, 1, 5], [2, 5, 0]), 0)
        self.assertIsNone(voter.agreement([1, 2, 5], [1, 5, 0]))
        self.assertIsNone(voter.agreement([3, 1, 5], [1, 5, 0]))
        self.assertIsNone(SparseVote(["a", "b"], [0, 0]).agreement([0, 1], [1, 0]))

    def test_common_label_requires_eight(self):
        voter = SparseVote(list("abcdefghij"), ["x"] * 10)
        self.assertEqual(voter.agreement(list(range(8)), list(range(2, 10))), "x")
        self.assertIsNone(voter.agreement(list(range(7)), list(range(2, 10))))


class ServiceEvaluation(unittest.TestCase):
    def test_joint_records(self):
        report = read(RESULTS / "hint.json")
        pin = read(HERE / "hint-plan.json")
        self.assertEqual(
            pin["implementation"],
            digest(HERE.parent / "src/model_pool_mcp/rank_fusion.py"),
        )
        pairs = group(service_requests())
        self.assertEqual(len(pairs), 24)
        for name, (known, other) in pairs.items():
            service, method = name.split(".", 1)
            raw = report["services"][service]["full"]["methods"][method]
            view = open_set(known, other, 10)
            self.assertTrue(known.blockers() and other.blockers())
            self.assertEqual(known.scope.budget.case_seconds, 2400)
            self.assertEqual(view["pooled"]["precision"], raw["pooled_precision"])
            self.assertEqual(view["pooled"]["coverage"], raw["pooled_coverage"])
            self.assertEqual(view["loss"]["total"], raw["cost"]["10"])

    def corrupted(self, edit):
        data = read(RESULTS / "hint.json")
        edit(data)
        with (
            patch(
                "additional_records.read",
                side_effect=lambda p: data if p == RESULTS / "hint.json" else read(p),
            ),
            self.assertRaises(ValueError),
        ):
            list(service_requests())

    def test_cost_and_coverage(self):
        self.corrupted(lambda d: d["stats"]["team"].update(seconds=601))
        self.corrupted(
            lambda d: d["services"]["curekart"]["full"]["methods"]["sparse"].update(
                pooled_coverage=1.5
            )
        )

    def test_incomplete(self):
        self.corrupted(lambda d: d["transport"].update(fusions=2370))
        self.corrupted(lambda d: d["services"]["curekart"].update(disjoint=None))
        self.corrupted(lambda d: d["services"].pop("powerplay11"))
