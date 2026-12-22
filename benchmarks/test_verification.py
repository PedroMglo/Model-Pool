import unittest

import numpy as np
from claim_score import evaluate, summarize
from tsb_review import robust
from tsb_score import event_hits


class Verification(unittest.TestCase):
    def test_partial_rationale_not_grounded(self):
        claim = {"evidence": {"101": [{"sentences": [1, 2], "label": "SUPPORT"}]}}
        row = {"selected": [["101", 1]], "status": "ok", "relation": "entailment"}
        scored = evaluate(claim, row)
        self.assertEqual(
            (scored["tp"], scored["fn"], scored["correct"], scored["grounded"]),
            (1, 1, 1, 0),
        )
        grounded = evaluate(claim, {**row, "selected": [["101", 1], ["101", 2]]})
        self.assertEqual(grounded["grounded"], 1)
        missing = evaluate({"evidence": {}}, row)
        self.assertEqual(missing["unsupported_accepts"], 1)
        self.assertFalse(missing["correct"])
        self.assertFalse(missing["grounded"])

    def test_neutral_is_not_a_correct_verdict(self):
        rows = [
            evaluate(
                {"evidence": {}},
                {"status": "ok", "relation": "neutral", "selected": []},
            )
        ]
        stats = summarize(rows, [[0]])
        self.assertEqual(stats["coverage"], 0)
        self.assertIsNone(stats["verdict_precision"])
        self.assertIsNone(stats["sentence_micro_f1"])

    def test_event_edges_and_disconnected_alerts(self):
        labels = np.array([1, 1, 1, 0, 1, 0, 0, 1], dtype=bool)
        flags = np.array([1, 0, 1, 0, 0, 1, 0, 1], dtype=bool)
        self.assertEqual(event_hits(labels, flags), (3, 2))
        self.assertEqual(event_hits(flags, labels), (4, 3))
        self.assertEqual(event_hits(np.zeros(8), flags), (0, 0))

    def test_zero_mad_and_multiple_channels(self):
        matrix = np.array([[0, 1], [0, 2], [0, 3], [0, 4], [1, 5]])
        scores = robust(matrix)
        self.assertTrue(np.isfinite(scores).all())
        self.assertEqual(np.flatnonzero(scores > 3).tolist(), [4])
