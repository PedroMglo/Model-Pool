"""Audit timing series without loading models or exposing local messages."""

import unittest
from statistics import median

from session_score import RAW, REPORT, read, score


class ForecastOrder(unittest.TestCase):
    def test_receipt(self):
        data = read(RAW)
        result = score(data)
        self.assertEqual(result, read(REPORT))
        self.assertEqual(result["evaluation"]["n"], 48)
        self.assertEqual(result["evaluation"]["pilot_n"], 24)
        self.assertEqual(sum(r["estimate"] is None for r in data["rows"]), 96)
        for i, r in enumerate(data["rows"][96:], 96):
            times = [
                x["internal_ms"]
                for x in data["rows"][:i]
                if all(x[k] == r[k] for k in ("arm", "options", "lang"))
            ]
            self.assertEqual(r["estimate"]["median_elapsed_ms"], median(times))

    def test_reject_lookahead_and_bad_warning(self):
        data = read(RAW)
        data["rows"][0]["estimate"] = data["rows"][96]["estimate"]
        with self.assertRaisesRegex(ValueError, "Premature estimate"):
            score(data)
        data = read(RAW)
        p = data["receipt"]["probes"][-1]
        p["deadline_risk"] = not p["deadline_risk"]
        with self.assertRaisesRegex(ValueError, "History mismatch"):
            score(data)

    def test_reject_foreign_route_and_unsealed_time(self):
        data = read(RAW)
        data["rows"][96]["estimate"]["providers"] = ["other"]
        with self.assertRaisesRegex(ValueError, "History mismatch"):
            score(data)
        data = read(RAW)
        data["rows"][40]["elapsed_ms"] += 0.1
        with self.assertRaisesRegex(ValueError, "Timing receipt"):
            score(data)
