"""Independent decision checks on bilingual application lookup."""

import unittest
from unittest.mock import Mock

from shortlist_records import records
from shortlist_score import RAW, REPORT, calibrate, choices, read, score

from examples.translation_review import suggest


class TranslationReview(unittest.TestCase):
    def test_skip_cross_when_unanimity_impossible(self):
        for other in ([2, 1, 3], [1.5, 1.5, 3], [2, 2, 2]):
            callback = Mock()
            self.assertIsNone(suggest([[1, 2, 3], other], callback))
            callback.assert_not_called()

    def test_validate_positions_and_ties(self):
        for broken in (
            [1, 1, 3],
            [1, 2, 2],
            [True, 2, 3],
            [1, float("nan"), 3],
            [2, 1],
        ):
            with self.assertRaises(ValueError):
                suggest([[1, 2, 3], broken], Mock())
        ballots = [[1, 2.5, 2.5], [1, 3, 2]]
        self.assertEqual(suggest(ballots, lambda: (0, 0.5)), 0)
        self.assertIsNone(suggest(ballots, lambda: (0, 0.0)))
        self.assertIsNone(suggest(ballots, lambda: (2, 1)))
        with self.assertRaises(ValueError):
            suggest(ballots, lambda: (3, 1))

    def test_calibration_scope_and_strict_threshold(self):
        data = read(RAW)["cases"]
        with self.assertRaises(ValueError):
            calibrate(data[1:17])
        for item in data:
            arms = item["run"]["arms"]
            self.assertIsNone(choices(arms, arms["cross"]["gap"])["margin"])

    def test_reconstruct_paired_decision(self):
        data = read(RAW)
        report = score(data)
        self.assertEqual(report, read(REPORT))
        correct = wrong = omitted = calls = 0
        for item in data["cases"][16:]:
            arms = item["run"]["arms"]
            cross = arms["cross"]
            review = Mock(return_value=(cross["top"], cross["gap"]))
            decision = suggest(list(arms["duo"]["ranks"].values()), review)
            calls += review.call_count
            if decision is not None:
                correct += decision == item["gold"]
                wrong += decision != item["gold"]
            elif item["gold"] is not None:
                omitted += 1
        check = report["evaluation"]
        expected = check["methods"]["triple"]
        self.assertEqual(
            (correct, wrong, 10 * wrong + omitted),
            (expected["correct"], expected["wrong"], expected["loss"]),
        )
        self.assertEqual(32 - calls, check["optional_replay"]["skippable_cross_calls"])
        experiments = list(records())
        self.assertEqual(len({x.key for x in experiments}), 48)
        self.assertTrue(all("not_mcp" in x.blockers() for x in experiments))

    def test_reject_tampering(self):
        obj = read(RAW)
        obj["cases"][0]["run"]["arms"]["duo"]["peak"] = 1
        with self.assertRaisesRegex(ValueError, "Prediction changed"):
            score(obj)
