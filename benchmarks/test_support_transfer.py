"""Cross-check consumer admission and the aggregated two-service study."""

import copy
import unittest
from itertools import permutations

import support_records as source
from clinc_transfer import group
from squad_context import read

from examples.example_vote import ExampleVote
from examples.support_vote import SupportVote
from model_pool_mcp.open_set import open_set
from model_pool_mcp.review_selection import ReviewLimits, review_options


class Support(unittest.TestCase):
    def test_skip_before_first_provider(self):
        def forbidden():
            raise AssertionError("Provider called")
            yield []

        voter = SupportVote(["a", "b", "c"] * 3, [1] * 9)
        self.assertEqual(voter.eligible, frozenset())
        self.assertEqual(voter.cascade(forbidden()), (None, 0, "insufficient_support"))

    def test_conflicts_never_fund_a_vote(self):
        docs = ["A b", "a    B", "other", "last", "LAST", "c", "d", "e"]
        labels = [1, 1, 1, 1, 2, 2, 2, 2]
        voter = SupportVote(docs, labels, required=3)
        self.assertEqual(voter.eligible, {2})
        for ranking in permutations(range(len(docs)), 3):
            values = {labels[i] for i in ranking}
            valid = len(values) == 1 and set(ranking) == {5, 6, 7}
            self.assertEqual(voter.ballot(list(ranking))[1], 2 if valid else None)
        with self.assertRaises(ValueError):
            voter.ballot([5, 6, 7, True])
        self.assertEqual(voter.cascade([[0, 2, 5], [5, 6, 7]]), (None, 2, "conflict"))

    def test_defaults_are_unchanged(self):
        docs = [f"word {i}" for i in range(16)]
        labels = [0] * 8 + [1] * 8
        voter = SupportVote(docs, labels)
        original = ExampleVote(docs, labels)
        for i in range(16):
            ranks = [list(range(i, min(i + 8, 16))), list(range(8))]
            self.assertEqual(voter.cascade(ranks), original.cascade(ranks))
        for bad in (True, 0, 1, 3.0, "3", 9):
            with self.assertRaises(ValueError):
                SupportVote(docs, labels, required=bad)

    def test_short_prefix_cannot_cherry_pick(self):
        voter = SupportVote(["a", "b", "c", "d", "e"], [1, 2, 1, 1, 1], required=3)
        self.assertEqual(voter.ballot([0, 1, 2, 3, 4]), (1, None))
        self.assertEqual(voter.ballot([0, 2, 3, 1]), (1, 1))
        self.assertEqual(voter.ballot([0, 2]), (None, None))

    def test_published_results_match_open_set_recount(self):
        report = read(source.SOURCE)
        rows = list(source.records())
        self.assertEqual(len({r.key for r in rows}), 30)
        self.assertTrue(all(r.blockers() for r in rows))
        pairs = group(rows)
        self.assertEqual(len(pairs), 15)
        for key, (a, b) in pairs.items():
            block, method = key.split(".")
            self.assertNotEqual(block, "webapps-8")
            rule = report["results"][block]["views"]["all"]["quality"][method]
            for price in (1, 10, 50):
                check = open_set(a, b, price)
                self.assertEqual(check["loss"]["total"], rule["loss"][str(price)])
                self.assertEqual(check["pooled"]["precision"], rule["precision"])
                self.assertEqual(check["pooled"]["coverage"], rule["coverage"])
        with self.assertRaises(ValueError):
            review_options(
                [pairs["ubuntu-3.pair"], pairs["webapps-3.pair"]],
                ReviewLimits(error_cost=10, minimum_coverage=0.3),
            )

    def test_receipt_rejects_inventory_and_policy_drift(self):
        pin = read(source.PLAN)
        report = read(source.SOURCE)
        for corrupt in (
            lambda x: x["webapps-8"]["eligible"].append("other"),
            lambda x: x["webapps-8"]["costs"]["pair"]["events"].update(worker=1),
            lambda x: x["ubuntu-3"]["costs"]["e5"]["events"].update(online_worker=1),
            lambda x: x["ubuntu-3"]["costs"]["mini"].update(query_batches=0),
            lambda x: x["ubuntu-8"]["views"]["all"]["quality"]["pair"].update(
                accepted=200
            ),
            lambda x: x["webapps-3"]["views"]["all"]["paired"]["pair-mini"].update(
                recovered=70
            ),
            lambda x: x.pop("ubuntu-8"),
        ):
            sample = copy.deepcopy(report)
            corrupt(sample["results"])
            with self.assertRaises(ValueError):
                list(source.entries(pin, sample))
