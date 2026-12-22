"""Standalone guard, mixing, scoring and sealed aggregate controls."""

import itertools
import unittest
from copy import deepcopy
from unittest.mock import patch

import falar_score
import minds_audio as speech
import minds_match as match
from minds_match_score import REPORT, audit_speech, qualifies
from transcript_score import measure, summarize

from examples.phrase_check import distance, phrase_check, tokens


class Phrases(unittest.TestCase):
    def test_distance(self):
        sequences = [
            list(seq) for n in range(5) for seq in itertools.product("ab", repeat=n)
        ]
        for a, b in itertools.product(sequences, repeat=2):
            self.assertEqual(distance(a, b), len(falar_score.align(a, b)))

    def test_consecutive_words_and_limit(self):
        self.assertEqual(tokens("É, assim em 2026!"), tokens("E\u0301 assim em 2026"))
        self.assertEqual(
            phrase_check(["a b c d e f g h i j"], ["a b c d 1 2 3 4 i j"]), {(0, 0)}
        )
        self.assertFalse(phrase_check(["a b c d e f g h i j"], ["a b c d 1 2 3 4 5 j"]))
        self.assertFalse(phrase_check(["a b c d e f g h i j"], ["a b c x e f g y i j"]))
        self.assertFalse(phrase_check(["a b c"], ["a b c"]))
        self.assertRaises(ValueError, phrase_check, ["x" * 4097], ["x"])

    def test_ties_and_repeats(self):
        text = "a b c d e"
        self.assertFalse(phrase_check([text, text], [text]))
        self.assertFalse(phrase_check([text], [text, text]))
        self.assertEqual(phrase_check([text, ""], ["", text]), {(0, 1)})

    def test_inventory(self):
        groups = [list(range(i * 8, (i + 1) * 8)) for i in range(14)]
        rows = list(match.layout("pt-PT", groups))
        self.assertEqual([len(x[-1]) for x in rows], [56, 28, 0] * 2)
        self.assertEqual(set(rows[0][1]) | set(rows[3][1]), set(range(112)))
        for _, left, right, truth in rows:
            self.assertEqual(
                {(i, right.index(x)) for i, x in enumerate(left) if x in right}, truth
            )
            for column in left, right:
                self.assertEqual([len(set(column) & set(g)) for g in groups], [4] * 14)
        groups[2][4] = 0
        with self.assertRaises(ValueError):
            list(match.layout("pt-PT", groups))

    def test_omissions(self):
        row = {
            "seconds": 1.0,
            "duration": 2,
            "steps": 1,
            "loads": 1,
            "peak": 10,
            "error": "empty",
            "status": "abstain",
        }
        data = {(lang, i): dict(row) for lang in speech.SIZES for i in range(112)}
        with patch.object(speech, "column", return_value=["um dois"] * 112):
            summary = audit_speech(data)
            self.assertEqual(summary["pt"]["word_error_rate"], 1)
            self.assertEqual(summary["en"]["deletions"], 224)
            data["en-US", 1]["status"] = "ok"
            self.assertRaises(ValueError, audit_speech, data)

    def test_empty_and_tied_decisions(self):
        row = summarize(measure(1, {(0, 0)}, set()))
        self.assertIsNone(row["precision"])
        self.assertFalse(qualifies({"x": row}, "x"))
        row = summarize(measure(1, {(0, 0)}, {(0, 0)}))
        self.assertFalse(qualifies({"x": row, "y": row}, "x"))
        bad = summarize(measure(1, set(), {(0, 0)}))
        self.assertFalse(qualifies({"x": bad}, "x"))


class RunAudit(unittest.TestCase):
    def test_changes(self):
        from minds_audio_records import audit

        report = speech.read(REPORT)
        audit(report)
        for keys, value in [
            (("audio", "pt", "word_error_rate"), -1),
            (("audio", "en", "clips"), 111),
            (("audio", "pt", "insertions"), -1),
            (("seals", "speech"), ""),
            (("mcp_calls", "preview"), 0),
            (("cells", "pt-full", "arms", "review", "coverage"), -1),
            (("batches", "en-0-none", "usable"), 0),
            (("batches", "pt-0-none", "counts", "phrase"), [1, 0, 0]),
            (("batches", "en-1-partial", "calls", "mini", "steps"), 0),
            (("cells", "pt-none", "pipeline_seconds", "review"), 0),
            (("cells", "en-full", "changes_from_strong", "phrase", "prevented"), 999),
            (("all_conditions", "phrase"), not report["all_conditions"]["phrase"]),
        ]:
            with self.subTest(path=keys):
                changed = deepcopy(report)
                target = changed
                for field in keys[:-1]:
                    target = target[field]
                target[keys[-1]] = value
                self.assertRaises(ValueError, audit, changed)


if __name__ == "__main__":
    unittest.main()
