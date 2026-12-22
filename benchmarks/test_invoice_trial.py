"""Audit the two invoice studies from public summaries alone."""

import unittest
from unittest.mock import patch

import additional_records as ledger
import invoice_trial as trial
from check import HERE, digest


class Headers(unittest.TestCase):
    def test_money(self):
        for text, value in (("9", 900), ("9.1", 910), ("0.02", 2)):
            self.assertEqual(trial.cents(text), value)
        for text in ("12.345", "1e2", "1,23", "-3", "1."):
            with self.assertRaises(ValueError):
                trial.cents(text)

    def test_changed_input(self):
        amounts = [900, 12, 912, 311, 601]
        self.assertTrue(trial.consistent(amounts))
        self.assertFalse(trial.consistent([900, 12, 912, 311, 600]))
        self.assertTrue(trial.consistent([900, None, 912, None, 912]))
        for lang in ("pt", "en"):
            text = trial.render(lang, "ABC", amounts)
            changes = list(trial.changes(lang, "ABC", amounts))
            self.assertEqual(len(set(changes + [text])), 5)
            self.assertEqual(text.count("ABC"), 5)
            self.assertIn("USD", changes[2])
            self.assertEqual(changes[3].count("ABC"), 6)

    def test_original(self):
        rows = list(ledger.invoice_examples())
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertEqual(row.cases, 31)
            self.assertEqual(row.decisions.accepted, 13)
            self.assertEqual(row.decisions.correct, 13)
            self.assertEqual(row.decisions.failures, 17)
            self.assertEqual(row.decisions.traced, 31)
            self.assertEqual(
                row.blockers(), ["no_independent_evaluation", "execution_failure"]
            )

    def test_controls(self):
        for edit in (
            lambda d: d["controls"].update(unsafe=1),
            lambda d: d["controls"].update(critical=61),
            lambda d: d["summary"]["en"]["ask"].update(traced=30),
            lambda d: d["summary"]["pt"]["analyze"]["by_currency"]["EUR"].update(ok=15),
        ):
            data = ledger.read(ledger.RESULTS / "invoice.json")
            edit(data)
            with (
                patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
                self.assertRaises(ValueError),
            ):
                list(ledger.invoice_examples())

    def test_paired(self):
        data = ledger.read(ledger.RESULTS / "invoice-currency.json")
        pin = data["receipt"]
        self.assertEqual(pin, ledger.read(HERE / "invoice-currency-plan.json"))
        self.assertEqual(pin["original"], digest(ledger.RESULTS / "invoice.json"))
        self.assertEqual(pin["adapter"], digest(HERE / "invoice_currency.py"))
        self.assertEqual(pin["distinct_headers"], 18)
        self.assertLess(data["peak"], pin["policy"]["max_mib"] * 1024)
        self.assertLess(data["max_case"], pin["case_seconds"])
        self.assertEqual(
            data["controls"],
            {"mutations": 496, "critical": 124, "cli": 10, "wrong_code": 62},
        )
        for lang in ("pt", "en"):
            for mode, correct, partial in (("original", 13, 1), ("explicit", 29, 2)):
                row = data["summary"][mode][lang]
                self.assertEqual(row["parity"], 31)
                self.assertEqual(row["accepted"], correct)
                self.assertEqual(row["correct"], correct)
                self.assertEqual(row["partial_correct"], partial)
            self.assertEqual(
                data["changes"][lang],
                {"recovered": 16, "lost": 0, "unique_explicit_correct": 16},
            )
