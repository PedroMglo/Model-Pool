"""Audit joint vs separate calls using only aggregate receipts."""

import json
import unittest

from check import HERE, LOCK, digest
from shared_speech_score import locations


class SharedSpeech(unittest.TestCase):
    def test_match_coordinates(self):
        segments = [
            {"start": 0, "text": "Quem que\nqueque"},
            {"start": 1.5, "text": " que?"},
        ]
        self.assertEqual(
            locations(segments), [[0, 1, 6], [0, 2, 1], [0, 2, 4], [1.5, 1, 2]]
        )

    def test_sealed_comparison(self):
        pin = json.loads((HERE / "shared-speech-plan.json").read_text())
        data = json.loads((HERE / "results/shared-speech.json").read_text())
        self.assertEqual(data["receipt"], pin)
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "shared_speech.py"))
        for k, v in pin["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertRegex(data["sealed"], "^[0-9a-f]{64}$")
        self.assertLess(data["max_case_seconds"], pin["case_seconds"])
        self.assertEqual(pin["n"], 24)
        self.assertEqual(len(data["parity"]), 3)
        for parity in data["parity"]:
            self.assertEqual(len(parity), 3)
        for name, loads, steps in (("joint", 24, 48), ("separate", 48, 72)):
            row = data["costs"][name]
            self.assertEqual(row["calls"], loads)
            self.assertEqual(row["loads"] + row.get("failed_calls", 0), loads)
            self.assertLessEqual(row["steps"], steps)
            self.assertLessEqual(row["exact_locations"], row["complete"])
            self.assertLessEqual(row["peak_kib"], pin["policy"]["max_mib"] * 1024)
            self.assertGreater(row["seconds"], 0)
            self.assertAlmostEqual(row["wer"], row["edits"] / row["words"])
        a, b = data["costs"].values()
        self.assertEqual(a["words"], b["words"])
        self.assertEqual(a["tp"] + a["fn"], b["tp"] + b["fn"])
        if data["paired"]["same_transcript"] == pin["n"]:
            self.assertEqual(a["edits"], b["edits"])
        if data["paired"]["same_locations"] == pin["n"]:
            self.assertEqual((a["tp"], a["fp"]), (b["tp"], b["fp"]))

    def test_decoding_repetition(self):
        data = json.loads((HERE / "results/speech-stability.json").read_text())
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "speech_stability.py"))
        self.assertEqual(data["source"], digest(HERE / "results/shared-speech.json"))
        for mode in ("adaptive", "fixed"):
            r = data["results"][mode]
            self.assertEqual(r["by_arm"], {"joint": 4, "transcribe": 4})
            variants = [v["variant"] for v in r["calls"]]
            self.assertEqual(len(variants), 8)
            self.assertEqual(set(variants), set(range(r["distinct"])))
            self.assertEqual(
                r["matched_pairs"],
                sum(a == b for a, b in zip(variants[::2], variants[1::2], strict=True)),
            )
            for key in set(variants):
                self.assertEqual(
                    len({v["edits"] for v in r["calls"] if v["variant"] == key}), 1
                )

    def test_refusal_propagates(self):
        d = json.loads((HERE / "results/speech-guard-replay.json").read_text())
        self.assertEqual(d["adapter"], digest(HERE / "speech_stability_guard.py"))
        self.assertEqual(d["source"], digest(HERE / "results/speech-stability.json"))
        baseline, *protected = d["cases"]
        self.assertTrue(baseline["loop"] and baseline["returned"])
        self.assertEqual(
            (baseline["words"], baseline["edits"], baseline["insertions"]),
            (16, 230, 221),
        )
        self.assertEqual(
            [r["requested"] for r in protected],
            [["transcribe", "literal"], ["literal"], ["transcribe"]],
        )
        for r in protected:
            self.assertTrue(r["guard"])
            self.assertEqual(
                (r["status"], r["error"]), ("abstain", "speech_repetition")
            )
            self.assertFalse(r["returned"] or r["evidence"])

    def test_escalation_is_charged(self):
        report = json.loads((HERE / "results/speech-handoff.json").read_text())
        receipt = report["receipt"]
        self.assertEqual(receipt["protocol"], LOCK)
        self.assertEqual(receipt["adapter"], digest(HERE / "speech_handoff.py"))
        self.assertEqual(receipt["archive"], digest(HERE / "results/m01-coraa.json"))
        live = report["live"]
        self.assertEqual(live["cases"], 16)
        self.assertEqual(live["cases"] + live["escalated"], live["requests"])
        self.assertEqual(live["escalated"], live["improved_over_silence"])
        self.assertEqual(live["same_as_archived"], live["cases"])
        rows = report["replay"]
        flags = json.loads((HERE / "results/m01-loops-rows.json").read_text())["coraa"][
            "whisper-base.fixed"
        ]
        self.assertEqual(live["escalated"], flags["rejected"])
        self.assertEqual(
            rows["escalation"]["calls"], rows["base"]["calls"] + live["escalated"]
        )
        self.assertEqual(
            rows["escalation"]["edits"],
            rows["base"]["edits"] - flags["rejected_edits"] + live["rescue_edits"],
        )
        self.assertEqual(
            rows["guarded"]["edits"] - rows["escalation"]["edits"],
            live["rescue_words"] - live["rescue_edits"],
        )
        for r in rows.values():
            self.assertEqual(r["words"], 5731)
            self.assertEqual(r["over_budget"], 0)
            self.assertAlmostEqual(r["wer"], r["edits"] / r["words"])

    def test_engine_recovery(self):
        report = json.loads((HERE / "results/speech-recovery-engine.json").read_text())
        previous = json.loads((HERE / "results/speech-handoff.json").read_text())
        proof = report["receipt"]
        self.assertEqual(proof["protocol"], LOCK)
        self.assertEqual(proof["adapter"], digest(HERE / "speech_recovery_trial.py"))
        for k, v in proof["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        for k in ("partition", "models", "archive", "isolation"):
            self.assertEqual(proof[k], previous["receipt"][k])
        rows = report["cases"]
        self.assertEqual(len(rows), 16)
        self.assertEqual(
            rows[0]["denials"],
            [
                "step_budget",
                "model_excluded",
                "model_excluded",
                "resource_budget",
                "independent_verification_unavailable",
            ],
        )
        for i, row in enumerate(rows):
            self.assertEqual(row["flagged"], i < 8)
            self.assertEqual(row["steps"], 3 if i < 8 else 2)
            self.assertEqual(row["model"], "whisper-small" if i < 8 else "whisper-base")
            self.assertTrue(row["same_archive"])
            self.assertTrue(0 < row["peak"] <= proof["policy"]["max_mib"] * 1024)
            self.assertTrue(0 < row["seconds"] <= proof["policy"]["max_seconds"])
            if i in (0, 8):
                self.assertEqual(row["parity"], [True] * 3)
        for k in ("edits", "words"):
            self.assertEqual(sum(r[k] for r in rows), previous["live"][k])
            self.assertEqual(
                sum(r[k] for r in rows[:8]), previous["live"]["rescue_" + k]
            )

    def test_transfer_arm_costs(self):
        plan = HERE / "speech-brazil-plan.json"
        pin = json.loads(plan.read_text())
        report = json.loads((HERE / "results/speech-brazil.json").read_text())
        self.assertEqual(report["plan"], digest(plan))
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "speech_brazil.py"))
        self.assertEqual(
            pin["isolation"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        for name, expected in pin["helpers"].items():
            self.assertEqual(digest(HERE / name), expected)
        cases = report["cases"]
        self.assertEqual(len(cases), 14)
        self.assertEqual(set(report["results"]), {"base", "small", "fixed", "team"})
        self.assertEqual(set(report["parity"]), {"pt", "en", "cli"})
        for c in cases:
            self.assertLess(c["seconds"], pin["case_seconds"])
            errors = {k: v["edits"] for k, v in c["arms"].items()}
            team = errors.pop("team")
            self.assertEqual(c["exclusive"], team < min(errors.values()))
            self.assertEqual(c["loss"], team > max(errors.values()))
        for arm, result in report["results"].items():
            rows = [c["arms"][arm] for c in cases]
            for k in (
                "words",
                "edits",
                "steps",
                "accepted",
                "exact_count",
                "recovered",
            ):
                self.assertEqual(result[k], sum(r[k] for r in rows))
            self.assertAlmostEqual(result["seconds"], sum(r["seconds"] for r in rows))
            self.assertEqual(result["wer"], result["edits"] / result["words"])
            self.assertEqual(result["peak"], max(r["peak"] or 0 for r in rows))
            rates = [r["edits"] / r["words"] for r in rows]
            lower, upper = result["wer_ci"]
            self.assertTrue(min(rates) <= lower <= upper <= max(rates))
            deltas = [
                c["arms"]["team"]["edits"] - row["edits"]
                for c, row in zip(cases, rows, strict=True)
            ]
            self.assertEqual(result["team_wins"], sum(d < 0 for d in deltas))
            self.assertEqual(result["team_losses"], sum(d > 0 for d in deltas))
            for r in rows:
                self.assertEqual(r["accepted"], int(r["error"] is None))
                self.assertLessEqual(r["exact_count"], r["accepted"])
                if r["accepted"]:
                    self.assertEqual(r["loads"], 1 + r["recovered"])
                    self.assertEqual(r["steps"], 2 + r["recovered"])
                    self.assertLessEqual(r["peak"], pin["policy"]["max_mib"] * 1024)
