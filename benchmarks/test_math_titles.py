"""Exercise the shortlist protocol with synthetic ballots and the aggregate receipt."""

import unittest
from unittest.mock import patch

import math_rank as trial
import math_records as ledger
from squad_context import read


def ballot():
    # An isolated BM25 vote competes with the two agreeing encoders.
    return {
        k: list(range(start, start + 16))
        for k, start in zip(trial.NAMES, (16, 0, 0), strict=True)
    }


class ReviewSlots(unittest.TestCase):
    def test_reserved_gain_and_displacement(self):
        row = trial.shortlist(ballot(), 32)
        self.assertEqual(row[trial.TEAM][:8], list(range(8)))
        self.assertEqual(row[trial.TARGET], [0, 1, 2, 3, 4, 5, 16, 17])
        self.assertEqual(row[trial.ADAPTIVE], row[trial.TARGET])
        stats = trial.evaluate(
            {"q": row, "r": row, "s": row}, {"q": {16, 17}, "r": {17}, "s": {7}}
        )
        self.assertEqual(stats["units"], 2)
        pair = stats["versus"][trial.TEAM]
        self.assertEqual((pair["improved"], pair["worse"]), (2, 1))
        self.assertEqual(stats["lost_by_team"], 1)
        self.assertFalse(stats["signal"])

    def test_agreement_requires_two_complete_sets(self):
        votes = ballot()
        votes["bm25"] = list(reversed(range(8)))
        votes[trial.NAMES[2]] = list(range(16, 32))
        row = trial.shortlist(votes, 32)
        self.assertTrue(trial.early_stop(row))
        self.assertEqual(row[trial.ADAPTIVE], row[trial.PAIR])
        self.assertNotEqual(row[trial.ADAPTIVE], row[trial.TARGET])
        for n in (0, 7):
            self.assertFalse(
                trial.early_stop({key: list(range(n)) for key in trial.NAMES})
            )

    def test_corrupt_ballot(self):
        for votes in (
            {"bm25": []},
            {**ballot(), "bm25": [1, 1]},
            {**ballot(), "bm25": [32]},
        ):
            with self.assertRaises(ValueError):
                trial.shortlist(votes, 32)

    def test_bound_to_corpus_order_and_query(self):
        row = trial.shortlist(ballot(), 32)

        def scopes(documents):
            parts = {"query": ["a", "b"], "passage": documents}
            return [
                req["inputs"]["rank_fusion"]["lists"][0]["scope"]
                for _, req, _, _ in trial.requests(parts, [row, row])
            ]

        values = scopes(range(32))
        self.assertEqual(values[0], values[1])
        self.assertNotEqual(values[0], values[2])
        self.assertNotEqual(values[0], scopes(range(31, -1, -1))[0])

    def test_no_inference_from_one_component(self):
        row = trial.shortlist(ballot(), 32)
        with self.assertRaisesRegex(ValueError, "independent"):
            trial.evaluate({"q": row, "r": row}, {"q": {16}, "r": {16, 17}})

    def test_missing_method_fails_closed(self):
        row = trial.shortlist(ballot(), 32)
        row.pop(trial.ADAPTIVE)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            trial.evaluate({"q": row}, {"q": {8}})


class PublishedReview(unittest.TestCase):
    def test_only_diagnostics(self):
        self.assertEqual(read(trial.PLAN), trial.plan())
        rows = list(ledger.records())
        self.assertEqual(len(rows), 12)
        self.assertEqual(sum(r.scope.channel == "reference" for r in rows), 1)
        for row in rows:
            self.assertEqual(row.cases, 804)
            self.assertIsNone(row.decisions)
            self.assertIn("no_independent_evaluation", row.blockers())

    def test_invalid_claims(self):
        pin = read(trial.PLAN)
        report = read(trial.RESULT)
        for key, value in (
            ("promotion", True),
            ("signal", not report["signal"]),
            ("lost_by_team", report["lost_by_team"] + 1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ledger.audit_pairs({**report, key: value}, pin)
        report["versus"][trial.TEAM]["worse"] += 1
        with self.assertRaises(ValueError):
            ledger.audit_pairs(report, pin)

    def test_unexpected_worker_rejected(self):
        report = read(trial.RESULT)
        report["fusion"]["events"]["worker"] = 1
        with (
            patch.object(
                ledger,
                "read",
                side_effect=lambda p: report if p == trial.RESULT else read(p),
            ),
            self.assertRaisesRegex(ValueError, "execution"),
        ):
            list(ledger.records())
