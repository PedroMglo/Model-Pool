"""Confirm date boundaries, source identity and all seasonal controls offline."""

import json
import unittest

import climate_score as scoring
import climate_trial as trial
from check import HERE, LOCK, digest
from test_duo import sequence


def lines():
    return [
        f"{region}001{year}" + "".join(f"{month:7.2f}" for month in range(1, 13))
        for region in trial.REGIONS
        for year in range(2000, 2026)
    ]


class RegionalTransfer(unittest.TestCase):
    def test_calendar(self):
        rows = lines()
        data = trial.extract(rows[::-1], "01")
        self.assertEqual(len(data), 9)
        self.assertEqual(data[101], list(range(1, 13)) * 26)
        self.assertEqual(trial.extract(["1010011999", "1010012026", *rows], "01"), data)

    def test_missing_and_wrong_elements(self):
        rows = lines()
        for damaged in (
            rows[1:],
            rows + [rows[0]],
            [rows[0][:10] + "  -9.99" + rows[0][17:], *rows[1:]],
            [rows[0].replace("0012000", "0022000"), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                trial.extract(damaged, "01")

    def test_no_future_in_calendar_or_initial_controls(self):
        seq = list(range(312))
        choice = scoring.fixed(seq)
        seq[216:] = [1000] * 96
        self.assertEqual(scoring.fixed(seq), choice)
        self.assertEqual(scoring.errors(seq, 216)["calendar_median"], 895.5)
        self.assertEqual(scoring.errors(seq, 222)["calendar_median"], 889.5)

    def test_replay_and_tamper(self):
        seq, rows = sequence(12)
        report = scoring.evaluate(seq, rows)
        self.assertEqual(len(report["methods"]), 16)
        self.assertEqual(len(report["semesters"]), 16)
        rows[0]["results"][scoring.PAIR]["point"][0] += 1
        with self.assertRaises(ValueError):
            scoring.evaluate(seq, rows)

    def test_design(self):
        pin = json.loads(trial.PLAN.read_text())
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["dictionary"], trial.README)
        self.assertEqual(pin["sources"], trial.SOURCES)
        self.assertEqual(pin["modes"], trial.base.MODES)
        self.assertEqual(pin["regions"], list(range(101, 110)))
        for file, value in pin["helpers"].items():
            self.assertEqual(value, digest(HERE / file))
