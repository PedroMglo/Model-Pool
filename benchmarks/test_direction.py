"""Boundary checks for two readings, displaced controls and comparison costs."""

import unittest
from unittest.mock import AsyncMock, patch

import direction_trial
from direction_score import alert_scores, classification, compare
from direction_trial import rows, tasks

from examples.contradiction_review import review_contradictions
from examples.queued_contradictions import queued_review


def prediction(i, score):
    return {
        "index": i,
        "relation": "contradiction",
        "scores": {"entailment": 0, "neutral": 1 - score, "contradiction": score},
    }


def response(scores, rev="rev"):
    result = {"relations": [prediction(i, score) for i, score in enumerate(scores)]}
    proof = {
        "id": "e",
        "capability": "verify_claim",
        "value": result,
        "location": {"pair_indices": list(range(len(scores)))},
        "provenance": {"model": "one", "revision": rev},
    }
    return {
        "status": "ok",
        "result": result,
        "evidence": [proof],
        "result_evidence": {"verify": ["e"]},
    }


PAIRS = [{"evidence": "p" + str(i), "claim": "h" + str(i)} for i in range(4)]


class DirectionClient(unittest.IsolatedAsyncioTestCase):
    async def test_threshold_and_position(self):
        client = AsyncMock(
            side_effect=[response([0.97999, 0.98, 0.90, 1]), response([0.95, 0.98])]
        )
        self.assertEqual(
            await review_contradictions(client, PAIRS), [False, False, False, True]
        )
        q = client.await_args_list[1].args[0]
        self.assertEqual(
            q["inputs"]["claim_pairs"],
            [{"evidence": "h1", "claim": "p1"}, {"evidence": "h3", "claim": "p3"}],
        )
        self.assertEqual(q["policy"]["max_steps"], 2)

    async def test_no_candidates(self):
        client = AsyncMock(return_value=response([0.97] * 4))
        self.assertEqual(await review_contradictions(client, PAIRS), [False] * 4)
        client.assert_awaited_once()
        for bad in ([], PAIRS * 17):
            with self.assertRaises(ValueError):
                await review_contradictions(client, bad)
        client.assert_awaited_once()

    async def test_no_partial_or_replaced_results(self):
        bad_order = response([1] * 4)
        bad_order["result"]["relations"][0]["index"] = False
        bad_score = response([1] * 4)
        bad_score["result"]["relations"][1]["scores"]["neutral"] = float("nan")
        bad_ref = response([1] * 4)
        bad_ref["result_evidence"] = {"verify": ["unrelated"]}
        for second in (
            bad_order,
            bad_score,
            bad_ref,
            {"status": "partial"},
            response([1]),
            response([1] * 4, "changed"),
        ):
            with self.assertRaises(ValueError):
                await review_contradictions(
                    AsyncMock(side_effect=[response([1] * 4), second]), PAIRS
                )


class DirectionQueue(unittest.IsolatedAsyncioTestCase):
    async def test_merge_second_readings_across_blocks(self):
        data = [{"claim": str(i), "evidence": "p"} for i in range(66)]

        async def analyze(q):
            n = len(q["inputs"]["claim_pairs"])
            if n == 64:
                data[63]["claim"] = "edited"
                return response([0.9] * 63 + [0.98])
            if q["inputs"]["claim_pairs"][0]["claim"] == "64":
                return response([1, 0.9])
            self.assertEqual(
                q["inputs"]["claim_pairs"],
                [{"claim": "p", "evidence": "63"}, {"claim": "p", "evidence": "64"}],
            )
            return response([1, 0.9])

        client = AsyncMock(side_effect=analyze)
        flags = await queued_review(client, data)
        self.assertEqual(client.await_count, 3)
        self.assertEqual([i for i, f in enumerate(flags) if f], [63])

    async def test_no_submission_on_bad_row(self):
        client = AsyncMock()
        for bad in ([], PAIRS * 17 + [{"claim": "broken"}], iter([])):
            with self.assertRaises(ValueError):
                await queued_review(client, bad)
        client.assert_not_awaited()

    async def test_review_is_atomic_across_batches(self):
        for bad in ({"status": "error"}, response([1] * 4, "other")):
            with self.assertRaises(ValueError):
                await queued_review(
                    AsyncMock(side_effect=[response([1] * 64), bad]), PAIRS * 17
                )


class DirectionAudit(unittest.TestCase):
    def test_displacement_skips_duplicate_premises(self):
        data = [*PAIRS]
        data[2] = data[2] | {"evidence": "p0"}
        with patch.object(direction_trial, "N", 4):
            forward, reverse, displaced = [
                q["inputs"]["claim_pairs"] for _, _, q in tasks(data)
            ]
        self.assertEqual(forward, data)
        self.assertEqual(reverse[2], {"evidence": "h2", "claim": "p0"})
        self.assertEqual(displaced[0], {"evidence": "p3", "claim": "h0"})

    def test_labels_need_seal(self):
        with (
            patch.object(direction_trial, "receipt", return_value={"seal": "new"}),
            patch.object(direction_trial, "read", return_value={"seal": "old"}),
            patch.object(direction_trial.subprocess, "check_output") as run,
        ):
            with self.assertRaisesRegex(ValueError, "Predictions changed"):
                rows(labels=True)
            run.assert_not_called()

    def test_precision_excludes_missing(self):
        self.assertIsNone(classification(["neutral"], [None])["precision"])
        result = alert_scores({1, 3}, {1, 2}, 4)
        self.assertEqual(result["loss"], 11)
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["coverage"], 0.5)

    def test_tied_control_and_unlabelled_row(self):
        pred = {
            arm: [prediction(i, s) for i, s in enumerate(scores)]
            for arm, scores in {
                "forward": [0.99, 0.99, 1, 0.95],
                "reverse": [0.90, 1, 1, 1],
                "displaced": [1, 0.97, 1, 0.91],
            }.items()
        }
        report = compare(
            PAIRS, ["neutral", "contradiction", None, "contradiction"], pred
        )
        self.assertEqual(report["no_consensus"], 1)
        self.assertEqual(report["forward_contradiction"]["accepted"], 2)
        for control in report["comparison"].values():
            self.assertEqual(control["review"]["loss"], 1)
            self.assertEqual(control["matched_volume_forward"]["loss"], 12)
            self.assertEqual(control["exclusive_review"], {"correct": 1, "wrong": 0})
            self.assertEqual(control["exclusive_control"], {"correct": 0, "wrong": 1})
