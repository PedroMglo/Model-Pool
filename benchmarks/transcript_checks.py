"""Run explicit controls on the transcript matching and accounting rules."""

import unittest
from copy import deepcopy

from transcript_records import PLAN, REPORT, audit, read
from transcript_score import measure, summarize, wins
from transcript_trial import cases

from examples.transcript_review import bigrams, evidence, extend, review


class TranscriptReview(unittest.TestCase):
    def test_empty_and_repeated_pairs(self):
        self.assertEqual(evidence(["oi"], ["oi"]), (set(), set(), set()))
        self.assertFalse(evidence(["a b c d"], ["a b c d", "a b c d"])[0])
        self.assertFalse(evidence(["a b", "a b"], ["a b"])[0])
        self.assertEqual(bigrams("Olá, PORTO"), bigrams("Ola\u0301 porto"))
        self.assertFalse(bigrams("sim") & bigrams("sim não"))

    def test_missing_and_conflicts(self):
        # Even two agreeing encoders need word-level support.
        row = review(["a b c d"], ["e f g h"], {(0, 0)}, {(0, 0)})
        self.assertTrue(row["agreement"])
        self.assertFalse(row["review"])
        self.assertEqual(extend({(0, 1)}, {(0, 0), (1, 1), (2, 2)}), {(0, 1), (2, 2)})
        self.assertRaises(ValueError, review, ["one"], ["two"], {(-1, 0)}, set())
        self.assertRaises(
            ValueError, review, ["one", "two"], ["one"], {(0, 0), (1, 0)}, set()
        )

    def test_consensus_and_ablation(self):
        a, b = ["a b c", "d e f g"], ["d e f g", "a b c"]
        row = review(a, b, {(0, 1)}, {(0, 1)})
        self.assertEqual(row["strong"], {(1, 0)})
        self.assertEqual(row["review"], {(0, 1), (1, 0)})
        self.assertEqual(review(a, b, {(0, 1)}, set())["review"], {(1, 0)})

    def test_no_vacuous_gain(self):
        blank = summarize(measure(3, set(), set()))
        self.assertIsNone(blank["precision"])
        self.assertIsNone(blank["recall"])
        self.assertEqual(blank["coverage"], 0)
        self.assertFalse(wins({"review": summarize(measure(3, {(0, 0)}, set()))}))
        match = summarize(measure(1, {(0, 0)}, {(0, 0)}))
        self.assertFalse(wins({"review": match, "control": match}))

    def test_confusions(self):
        counts = summarize(measure(4, {(0, 1), (2, 2)}, {(0, 0), (1, 1), (2, 2)}))
        self.assertEqual(
            (counts["correct"], counts["wrong"], counts["unsupported"]), (1, 2, 1)
        )
        self.assertEqual(counts["precision"], 1 / 3)
        self.assertEqual(counts["unsupported_rate"], 0.5)
        self.assertEqual(counts["recall"], 0.5)
        self.assertEqual(counts["utility"], -97)
        self.assertRaises(ValueError, measure, 3, set(), {(2, 2), (1, 2)})

    def test_sources(self):
        original = [(str(i), f"asr {i}", f"manual {i}") for i in range(11)]
        rows = list(cases({("pt", "A"): original}))
        self.assertEqual(len(rows), 6)
        self.assertEqual([len(truth) for _, _, _, truth in rows], [5, 2, 0] * 2)
        for _, left, right, truth in rows:
            expected = {
                (i, j)
                for i, a in enumerate(left)
                for j, b in enumerate(right)
                if a.split()[-1] == b.split()[-1]
            }
            self.assertEqual(expected, truth)
        self.assertTrue(set(rows[0][1]).isdisjoint(rows[3][1]))


class TranscriptAudit(unittest.TestCase):
    def test_corruption(self):
        plan, data = read(PLAN), read(REPORT)
        audit(plan, data)
        case = next(iter(data["batches"]))
        for path, value in (
            (("plan",), "invalid"),
            (("max_worker_kib",), -1),
            (("cells", "en-full", "groups_meeting_rule"), -1),
            (("cells", "pt-partial", "costs", "review", "seconds"), 0),
            (("cells", "pt-none", "costs", "strong", "loads"), 1),
            (("mcp_calls", "analyze"), 131),
            (("batches", case, "calls", "e5", "loads"), 1),
            (("batches", case, "calls", "mini", "steps"), 0),
            (("batches", case, "calls", "mini", "seconds"), 121),
            (("batches", case, "present"), 999),
            (("batches", case, "counts", "strong"), [1, 2, 3]),
            (("cells", "pt-partial", "arms", "review", "coverage"), -1),
            (("cells", "en-full", "review_minus_arm", "mini", "lost"), 999),
            (("all_conditions",), not data["all_conditions"]),
        ):
            with self.subTest(path=path):
                changed = deepcopy(data)
                child = changed
                for field in path[:-1]:
                    child = child[field]
                child[path[-1]] = value
                self.assertRaises(ValueError, audit, plan, changed)


if __name__ == "__main__":
    unittest.main()
