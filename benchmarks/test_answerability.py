"""Control pairs and the no-answer threshold require no model or external files."""

import copy
import unittest

from benchmarks import answerability as study
from benchmarks import quote_reader, quote_trial


def article(i):
    return {
        "title": f"article-{i}",
        "paragraphs": [
            {
                "context": "Sky 1. Sky 2.",
                "qas": [
                    {
                        "id": f"a{i}",
                        "question": "Which sky?",
                        "is_impossible": False,
                        "answers": [{"text": "Sky", "answer_start": 7}],
                    },
                    {"id": f"b{i}", "question": "Which moon?", "is_impossible": True},
                ],
            }
        ],
    }


class AbstentionStudy(unittest.TestCase):
    def test_extract_only_context_and_exclude_question_logits(self):
        source = " Lisboa — Porto "
        offsets = [(0, 0), (0, 19), (0, 0), (0, 7), (7, 9), (9, 16), (0, 0)]
        sequence = [None, 0, None, 1, 1, 1, None]
        start = [2, 200, 201, 5, 0, 1, 300]
        end = [3, 240, 203, 7, 1, 3, 310]
        score, a, b = quote_reader.passage_span(source, offsets, sequence, start, end)
        self.assertEqual((score, a, b), (7, 1, 7))
        self.assertEqual(source[a:b], "Lisboa")
        # A long lower-scoring span cannot overrule the null observation.
        start[0] = 50
        self.assertLess(
            quote_reader.passage_span(source, offsets, sequence, start, end)[0], 0
        )
        start[2] = float("nan")
        with self.assertRaises(ValueError):
            quote_reader.passage_span(source, offsets, sequence, start, end)

    def test_reader_span_budget_and_partial_overlap(self):
        offsets = [(0, 0)] + [(i, i + 1) for i in range(31)]
        score, a, b = quote_reader.passage_span(
            "x" * 31,
            offsets,
            [None] + [1] * 31,
            [0, 4] + [0] * 30,
            [0] * 31 + [5],
        )
        self.assertLessEqual(b - a, 30)
        self.assertEqual(score, 5)
        sample = {
            "lang": "pt",
            "split": "test",
            "contact": True,
            "cited": True,
            "negative": False,
            "exact": False,
            "overlap": True,
            "score": 3,
        }
        grouped = quote_trial.summarize(
            [sample, {**sample, "negative": True, "overlap": False, "cited": False}], 3
        )
        self.assertEqual(grouped[0]["overlap"], 1)
        self.assertEqual(grouped[0]["exact"], 0)
        self.assertEqual(grouped[0]["false_accept"], 1)
        self.assertEqual(grouped[1]["positive_accept"], 0)
        self.assertIsNone(
            quote_trial.summarize([{**sample, "split": "pira"}], 2)[0]["exact"]
        )

    def test_paired_articles_and_both_labels_are_kept_together(self):
        items = [article(i) for i in range(10)]
        translations = list(reversed(copy.deepcopy(items)))
        pairs = study.pairs(items, translations)
        self.assertEqual(len(pairs), 20)
        self.assertEqual(sum(r[0] == "calibration" for r in pairs), 14)
        for en, pt in zip(pairs[::2], pairs[1::2], strict=True):
            self.assertEqual((en[1], pt[1]), ("en", "pt"))
            self.assertEqual((en[0], en[3]), (pt[0], pt[3]))
            self.assertEqual({q["is_impossible"] for q in en[3]}, {True, False})
        translations[0]["paragraphs"][0]["qas"][0]["answers"][0]["answer_start"] = 4
        self.assertEqual(len(study.pairs(items, translations)), 18)
        translations[0]["paragraphs"][0]["qas"][0]["is_impossible"] = True
        with self.assertRaises(ValueError):
            study.pairs(items, translations)

    def test_positions_prevent_credit_for_another_occurrence(self):
        par = article(1)["paragraphs"][0]
        body = par["context"]
        expected = study.spans(par["qas"][0], body)
        hits = [
            {
                "candidate": {
                    "source": {"revision": study.digest(body)},
                    "text": "Sky",
                    "start": i,
                    "end": i + 3,
                }
            }
            for i in (0, 7)
        ]
        self.assertEqual(study.locate(hits, body, expected), [False, True])
        hits[1]["candidate"]["end"] = len(body) + 1
        with self.assertRaises(ValueError):
            study.locate(hits, body, expected)

    def test_calibration_excludes_test_labels_and_rejects_ties(self):
        rows = [
            {
                "split": "calibration",
                "lang": lang,
                "negative": True,
                "contact": True,
                "score": i if lang == "en" else i + 1,
            }
            for lang in ("pt", "en")
            for i in range(100)
        ]
        rows += [
            {**rows[0], "score": 1000, "split": "test"},
            {**rows[1], "score": 999, "negative": False},
        ]
        self.assertEqual(study.cutoff(rows), 98)
        for row in rows:
            if (
                row["lang"] == "pt"
                and row["split"] == "calibration"
                and row["score"] >= 98
            ):
                row["score"] = 99
        self.assertEqual(study.cutoff(rows), 99)
        for row in rows:
            if row["lang"] == "pt" and row["split"] == "calibration":
                row["contact"] = False
        with self.assertRaises(ValueError):
            study.cutoff(rows)
