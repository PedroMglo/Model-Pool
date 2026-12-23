"""The index changes work per question. Quality still requires a source-location check."""

import unittest

from benchmarks import read_again as prep
from benchmarks import read_again_search as trial


class RepeatQueries(unittest.TestCase):
    def test_questions_and_references_are_paired(self):
        for kind in prep.DATABASES:
            cases = list(trial.cases(kind))
            self.assertEqual(len(cases), 16)
            self.assertEqual(sum(r[2] is None for r in cases), 2)
            for pt, en in zip(cases[::2], cases[1::2], strict=True):
                self.assertEqual((pt[0], en[0]), ("pt", "en"))
                self.assertEqual(pt[2], en[2])
                if kind == "video" and pt[2]:
                    who, first, last, _ = pt[2]
                    left, right = list(prep.WINDOWS.values())[
                        int(who.split("-")[1]) - 1
                    ]
                    self.assertLessEqual(left, first * 1000)
                    self.assertLessEqual(last * 1000, right)
        self.assertEqual(sum(b - a for a, b in prep.WINDOWS.values()), 30000)

    def test_exact_record_lines_and_timestamp(self):
        code = ("EX-6101", 1)
        item = {
            "source": {"locator": "record=11&lines=2-3"},
            "text": '{"ticket":"EX-6101"}',
        }
        self.assertFalse(trial.credit("csv", code, item))
        item["source"]["locator"] = "record=1&lines=2-3"
        self.assertTrue(trial.credit("csv", code, item))
        item["text"] = '{"ticket":"EX-61010"}'
        self.assertFalse(trial.credit("csv", code, item))
        target = ("source-1", 3, 5, "door")
        row = {
            "source": {"source_id": "source-1", "timestamp_start": 5},
            "text": "Door",
            "derivation": "ocr",
        }
        self.assertFalse(trial.credit("video", target, row))
        row["source"]["timestamp_start"] = 3
        self.assertTrue(trial.credit("video", target, row))
        row["derivation"] = "detection"
        self.assertFalse(trial.credit("video", target, row))
        row["source"]["source_id"] = "source-2"
        self.assertFalse(trial.credit("video", target, row, frame=True))

    def test_no_invented_break_even(self):
        rows = [
            {
                "target": True,
                "same_text": True,
                "same_frames": False,
                "direct_hybrid": {"elapsed_ms": x, "correct": True},
                "indexed_hybrid": {"elapsed_ms": 10, "correct": True},
            }
            for x in (100, 12, 16)
        ]
        data = {
            "created": True,
            "total_ms": 13,
            "tables": {prep.VISUAL: 10, prep.CAPTIONS: 5},
        }
        self.assertEqual(trial.compare(rows, data)["break_even"], 3)
        self.assertIsNone(trial.compare(rows, {**data, "created": False})["break_even"])
        for row in rows:
            row["direct_hybrid"]["elapsed_ms"] = 8
        self.assertIsNone(trial.compare(rows, data)["break_even"])
