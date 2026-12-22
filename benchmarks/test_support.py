"""Check the cutoff independently of engine routing and sealed examples."""

import unittest

from additional_records import RESULTS, read, support_retrieval
from check import HERE, LOCK, digest
from support_replay import replay
from support_score import LEX, A, B, predict


class Support(unittest.TestCase):
    def test_missing_and_unique_lexical(self):
        self.assertEqual(predict([{A: 1}], 2), (None, 0, "no_lexical_support", 0))
        votes = [{A: 1, LEX: 1}, {A: 2}]
        self.assertEqual(predict(votes, 2), (0, 1, LEX, 1))

    def test_tied_lexical_leaders_require_review(self):
        votes = [{A: 1, B: 1, LEX: 1.5}, {A: 2, B: 2, LEX: 1.5}]
        self.assertEqual(predict(votes, 1), (None, 0, "no_lexical_support", 0))
        self.assertEqual(predict(votes, 2), (0, 2, B, 2))
        votes[0][A] = votes[1][A] = 1.5
        self.assertEqual(predict(votes, 2), (None, 1, "ambiguous_primary", 2))

    def test_tie_straddles_limit(self):
        votes = [{LEX: 1, A: 2}, {LEX: 2.5, A: 1}, {LEX: 2.5, A: 3}]
        self.assertEqual(predict(votes, 2), (None, 1, "outside_limit", 1))
        with self.assertRaisesRegex(ValueError, "Unobserved"):
            predict(votes, 3)

    def test_reviewer_cannot_replace_primary(self):
        for first, second in [(1, 2), (1.5, 1.5)]:
            votes = [{LEX: 1, A: 2, B: first}, {LEX: 2, A: 1, B: second}]
            self.assertEqual(predict(votes, 2), (None, 2, "unconfirmed", 2))

    def test_replay_preserves_unknowns(self):
        votes = [{LEX: 1, A: 2, B: 2}, {LEX: 2, A: 1, B: 1}]
        result = replay(
            [({"votes": votes, "models": [A, B], "top": [1]}, ["negative", "unknown"])]
        )
        self.assertEqual(result["limits"]["1"]["withheld"], 1)
        self.assertEqual(result["limits"]["2"]["precision"], [0, 1])
        self.assertEqual(result["limits"]["2"]["cost"]["10"], [0, 10])

    def test_archived_ballots(self):
        data = read(RESULTS / "support-replay.json")
        self.assertEqual(data["protocol"], LOCK)
        self.assertFalse(data["promotion"])
        for path, stamp in data["files"].items():
            self.assertEqual(stamp, digest(HERE / path))
        for key, n in {
            "eng": 192,
            "por": 192,
            "faquad": 63,
            "titles_dev": 16,
            "titles_evaluation": 64,
        }.items():
            report = data["results"][key]
            self.assertEqual(report["n"], n)
            previous = 0
            for limit in ("1", "2", "8"):
                row = report["limits"][limit]
                self.assertEqual(sum(row["reasons"].values()), n)
                self.assertLessEqual(previous, row["loads"])
                self.assertLessEqual(row["loads"], report["current_loads"])
                previous = row["loads"]
                answers = n - row["withheld"]
                self.assertEqual(
                    answers, row["confirmed"] + row["negative"] + row["unknown"]
                )
                self.assertEqual(
                    row["precision"],
                    [row["confirmed"] / answers, (answers - row["negative"]) / answers],
                )

    def test_transfer_stays_diagnostic(self):
        rows = list(support_retrieval())
        self.assertEqual(len(rows), 9)
        ledger = read(RESULTS / "ledger.json")
        for r in rows:
            self.assertEqual((r.scope.channel, r.scope.split), ("joint", "diagnostic"))
            self.assertIn(r.key, ledger["records"])
        data = read(RESULTS / "support.json")
        self.assertEqual(
            data["checks"],
            {"fewer_loads": True, "lower_loss": True, "precision": False},
        )
        self.assertEqual(data["subsets"]["absent"]["methods"]["bounded"]["wrong"], 2)
        self.assertEqual(data["subsets"]["present"]["methods"]["bounded"]["wrong"], 1)
