"""Portable page visibility and abstention controls."""

import json
import unittest

from check import HERE, digest
from screen_replay import audit as replay_audit
from screen_score import audit, measure
from screen_trial import BINS, PLAN, clocks, predictions

from examples.screen_review import clean, suggest


class ScreenReview(unittest.TestCase):
    pages = ("Oak wood grain", "Maple syrup", "Pine forest", "Elm street")

    def test_speech_cannot_establish_presence(self):
        for screen in ("", "42! 1/35", "Oak"):
            row = suggest(self.pages, screen, "oak wood grain")
            self.assertEqual(row["speech"], 1)
            self.assertIsNone(row["selective"])
        self.assertEqual(clean("Page 12/24 at 14:55"), "page")

    def test_weak_visual_needs_corroboration(self):
        row = suggest(self.pages, "oak grain", "wood")
        self.assertIsNone(row["margin"])
        self.assertEqual(row["selective"], 1)
        self.assertIsNone(suggest(self.pages, "oak grain", "maple")["selective"])

    def test_visible_strong_wins_over_shifted_audio(self):
        for pages, number in ((self.pages, 1), (self.pages[::-1], 4)):
            row = suggest(pages, "oak wood grain", "maple")
            self.assertEqual(row["margin"], number)
            self.assertEqual(row["selective"], number)
            self.assertIsNone(row["fusion"])

    def test_tied_ocr_abstains(self):
        row = suggest(self.pages * 2, "oak wood grain", "wood")
        self.assertIsNone(row["screen"])
        self.assertIsNone(row["selective"])

    def test_correct_negative_is_not_accepted(self):
        keys = ["screen", "margin", "selective"]
        rows = [dict.fromkeys(keys, n) for n in (1, 2, None, 3, None)]
        rows[0]["margin"] = None
        rows[3]["margin"] = None
        result = measure([1, 1, 1, 0, 0], rows)["methods"]["selective"]
        self.assertEqual(result["precision"], 1 / 3)
        self.assertEqual(result["visible_coverage"], 2 / 3)
        self.assertEqual(result["visible_recall"], 1 / 3)
        self.assertEqual(
            result["paired_including_absence"]["margin"], {"gained": 1, "lost": 1}
        )
        for name in ("wrong_page", "false_presence", "missed", "correct_absence"):
            self.assertEqual(result[name], 1)

    def test_undefined_ratios_and_invalid_inputs(self):
        row = {"screen": None, "margin": None}
        method = measure([0], [row])["methods"]["margin"]
        self.assertIsNone(method["precision"])
        self.assertIsNone(method["visible_coverage"])
        for n in (-1, True, 36):
            with self.assertRaises(ValueError):
                measure([n], [row])
        with self.assertRaises(ValueError):
            measure([1], [{**row, "screen": 0}])
        with self.assertRaises(ValueError):
            predictions(self.pages, ["x"], ["x"])

    def test_tail_and_drift(self):
        rows = [f"n: {i} pts: 1 pts_time:{30 * i + 15}.01" for i in range(BINS - 1)]
        rows.append(f"n: {BINS - 1} pts: 3 pts_time:2583.01")
        self.assertEqual(clocks("\n".join(rows), 2586)[-1], 2583.01)
        with self.assertRaises(ValueError):
            clocks("\n".join(rows), 2587)
        with self.assertRaises(ValueError):
            clocks("\n".join(rows[:-1]), 2586)

    def test_plan_pins_consumer_and_replay(self):
        plan = json.loads(PLAN.read_text())
        original = HERE / "screen-plan.json"
        self.assertEqual(digest(original), plan["interrupted"]["plan"])
        prior = json.loads(original.read_text())
        for field in (
            "methods",
            "metrics",
            "frames",
            "times",
            "speech",
            "annotations",
            "engine",
            "policy",
        ):
            self.assertEqual(prior[field], plan[field])
        for name, value in plan["helpers"].items():
            self.assertEqual(digest(HERE / name), value)
        self.assertEqual(digest(HERE / "results/ocw.json"), plan["previous"])

    def test_missing_telemetry_is_not_zero_cost(self):
        row = {
            "status": "error",
            "code": "empty_result",
            "text": "",
            "revoked": True,
            "models": 1,
            "peak_kib": None,
            "seconds": 1.0,
            "parity": {},
        }
        report = audit([row])
        self.assertIsNone(report["peak_kib"])
        self.assertEqual(report["missing_peak"], 1)
        self.assertEqual(report["traced_success"], 0)
        self.assertEqual(audit([row, {**row, "peak_kib": 17}])["peak_kib"], 17)
        replay = replay_audit([row, {**row, "models": None}])
        self.assertEqual(replay["known_loads"], 1)
        self.assertEqual(replay["missing_loads"], 1)

    def test_receipts_link_pre_and_post_change_without_pooling_them(self):
        files = HERE / "results"
        original, trace, ask = [
            json.loads((files / name).read_text())
            for name in ("screen.json", "screen-trace.json", "screen-ask.json")
        ]
        self.assertEqual(original["plan"], digest(PLAN))
        self.assertEqual(
            original["audit_correction"], digest(HERE / "screen_replay.py")
        )
        self.assertEqual(trace["baseline"], digest(files / "screen.json"))
        self.assertEqual(trace["adapter"], digest(HERE / "screen_trace.py"))
        self.assertEqual(ask["trace"], digest(files / "screen-trace.json"))
        self.assertEqual(ask["adapter"], digest(HERE / "screen_ask.py"))
        self.assertNotEqual(trace["engine"], json.loads(PLAN.read_text())["engine"])
        self.assertEqual(ask["engine"], trace["engine"])
        measured = trace["changes"]
        self.assertEqual(measured["unchanged"], original["screens"]["nonempty"])
        self.assertEqual(
            measured["measured_abstention"],
            original["screens"]["errors"]["empty_result"],
        )
        self.assertEqual(sum(measured.values()), BINS)
        self.assertEqual(ask["revoked"], BINS)
        self.assertEqual(ask["methods"]["analyze"], measured)
        for key in ("pt", "en"):
            self.assertEqual(ask["methods"][key], measured)
            self.assertEqual(ask["equivalent"][key], BINS)
            self.assertEqual(ask["exact_result"][key], measured["unchanged"])
        for row in original["methods"].values():
            self.assertEqual(
                row["correct_page"] + row["wrong_page"] + row["missed"],
                original["visible"],
            )
            self.assertEqual(
                row["false_presence"] + row["correct_absence"], original["absent"]
            )
