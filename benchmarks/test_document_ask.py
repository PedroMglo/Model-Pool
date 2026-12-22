"""Audit the diagnostic population, domain separation and OCR agreement."""

import asyncio
import unittest
from unittest.mock import AsyncMock

import document_ask_records as records
from additional_records import read
from check import HERE, digest

from examples.field_review import review, single_value


def answer(*values):
    return {
        "status": "ok",
        "result": {
            "truncated": False,
            "fields": [{"field": "Invoice number", "value": v} for v in values],
        },
        "result_evidence": {"fields": ["e1"]},
    }


class FieldReview(unittest.TestCase):
    def test_only_one_complete_value(self):
        self.assertEqual(single_value(answer("42")), "42")
        for out in (
            answer(),
            answer("42", "42"),
            answer(" "),
            {**answer("x"), "status": "partial"},
            {**answer("x"), "result_evidence": {}},
        ):
            self.assertIsNone(single_value(out))

    def test_preserve_exact_identifiers(self):
        for other, reason in (
            ("004", "review"),
            ("4", "disagreement"),
            ("00A", "disagreement"),
            ("", "incomplete"),
        ):
            reader = AsyncMock(side_effect=[answer("004"), answer(other)])
            verdict = asyncio.run(review(reader, "en", "pt"))
            self.assertEqual(verdict["reason"], reason)
            self.assertEqual(
                verdict["candidate"], "004" if reason == "review" else None
            )
            self.assertEqual(reader.await_count, 2)

    def test_no_fallback_after_failure(self):
        reader = AsyncMock(side_effect=[answer("42"), TimeoutError()])
        with self.assertRaises(ValueError):
            asyncio.run(review(reader, "en", "en"))
        reader.assert_not_awaited()
        with self.assertRaises(TimeoutError):
            asyncio.run(review(reader, "en", "pt"))


class BilingualDocuments(unittest.TestCase):
    def test_replay_is_not_a_promotion(self):
        rows = list(records.records())
        self.assertEqual(len({r.key for r in rows}), 20)
        self.assertEqual(sum(r.cases for r in rows), 524)
        for r in rows:
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertEqual(r.decisions.selection, 1)
            self.assertEqual(r.decisions.traced, r.cases)
            if r.scope.domain.endswith("-absent") and r.scope.split == "replay":
                self.assertIsNone(r.decisions.precision)
                self.assertEqual(r.score, 1)

    def test_damaged_headers(self):
        name = "header-replay"
        for change in (
            lambda r: r.update(count=2),
            lambda r: r.update(present=False),
            lambda r: r.update(loads=3),
            lambda r: r.update(trace=None),
            lambda r: r.update(wall=55),
        ):
            pin, data = records.load(name)
            change(data["groups"]["en"]["text"][0])
            with self.assertRaises(ValueError):
                list(records.headers(name, pin, data))

    def test_damaged_page_sample(self):
        for change in (
            lambda r: r["hits"].update(baseline=50),
            lambda r: r.update(text="bad"),
            lambda r: r.update(language=False),
            lambda r: r.update(truncated=True),
        ):
            pin, data = records.load("page-pair")
            change(data["groups"]["table_tests"]["analyze_document"]["pt"])
            with self.assertRaises(ValueError):
                list(records.pages(pin, data))

    def test_document_metrics_count_properties(self):
        rows = list(records.pages(*records.load("page-pair")))
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertEqual(row.cases, 7)
            self.assertEqual(row.decisions.accepted, 0)
            self.assertEqual(
                row.score, (22 if row.scope.capability == "ocr" else 36) / 56
            )

    def test_second_read_receipt(self):
        plan = HERE / "header-confirm-plan.json"
        pin = read(plan)
        data = read(HERE / "results/header-confirm.json")
        self.assertEqual(data["lock"]["plan"], digest(plan))
        self.assertEqual(
            data["lock"]["events"], {"worker": 248, "server": 1, "started": 249}
        )
        self.assertEqual(
            pin["consumer"], digest(HERE.parent / "examples/field_review.py")
        )
        self.assertEqual(pin["adapter"], digest(HERE / "header_confirm.py"))
        self.assertEqual(pin["prior"], records.PINS["header-replay"][1])
        self.assertIs(data["promotion"], False)
        self.assertEqual(len(data["cases"]), 124)
        self.assertEqual(
            {tuple(r["key"]) for r in data["cases"]},
            {
                (i, l, p, "image")
                for i in range(31)
                for l in ("pt", "en")
                for p in (False, True)
            },
        )
        ref = records.load("header-replay")[1]["groups"]
        for row in data["cases"]:
            i, l, p, _ = row["key"]
            arms = row["arms"]
            self.assertEqual(
                arms[l]["outcome"], ref[l]["image"][2 * i + int(not p)]["outcome"]
            )
            self.assertEqual(set(arms), {"pt", "en"})
            self.assertTrue(sum(r["wall"] for r in arms.values()) <= row["wall"] < 60)
            self.assertEqual(row["proposed"], row["reason"] == "review")
            self.assertEqual(row["correct"], all(a["correct"] for a in arms.values()))
            if row["proposed"]:
                self.assertTrue(all(a["count"] == 1 for a in arms.values()))
