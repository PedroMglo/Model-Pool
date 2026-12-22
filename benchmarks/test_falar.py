"""Audit aggregate M01 evidence without requiring audio, PyArrow or Whisper."""

import json
import unittest

from check import HERE, LOCK, digest
from falar_inventory import groups
from falar_score import align, measure


class Speech(unittest.TestCase):
    def test_numeric_consensus_does_not_count_silence_as_agreement(self):
        from coraa_score import compare_sequences

        refs = {0: "Dois três", 1: "Não", 2: "9", 3: "Oito"}
        texts = {
            "whisper-base": {0: "Três dois", 1: "Nove", 2: "", 3: "Oito"},
            "whisper-small": {0: "Três dois", 1: "Nove", 2: "9", 3: "Oito"},
        }
        stats = compare_sequences(
            refs,
            {
                name + "." + mode: rows
                for name, rows in texts.items()
                for mode in ("adaptive", "fixed")
            },
        )
        self.assertIsNone(stats["negation"]["agree.fixed"]["precision"])
        self.assertEqual(stats["negation"]["agree.fixed"]["recall"], 0)
        row = stats["number"]["agree.fixed"]
        self.assertEqual(row["targets"], 3)
        self.assertEqual(row["accepted"], 3)
        self.assertEqual(row["correct"], 1)
        self.assertEqual(row["wrong_sequence"], 1)
        self.assertEqual(row["false_on_absent"], 1)
        self.assertAlmostEqual(row["coverage"], 2 / 3)
        self.assertAlmostEqual(row["precision"], 1 / 3)

    def test_inventory(self):
        manifest = json.loads((HERE / "falar-files.json").read_text())
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "falar_inventory.py"))
        self.assertEqual(len(manifest["files"]), 35)
        self.assertEqual(
            sum(r["size"] for r in manifest["files"].values()), 16844129447
        )
        for record in manifest["files"].values():
            for name, sha in record["metadata_ranges"].items():
                start, end = map(int, name.split(".")[-1].split("-"))
                self.assertTrue(0 <= start < end <= record["size"])
                self.assertRegex(sha, "^[0-9a-f]{64}$")
        results = manifest["results"]
        for split in results.values():
            self.assertEqual(split["rows"], sum(split["reasons"].values()))
        self.assertEqual(results["combined"]["reasons"]["candidate"], 223)
        self.assertEqual(results["test"]["after_joint_screen"], 223)
        self.assertEqual(results["dev"]["after_joint_screen"], 0)
        self.assertEqual(results["combined"]["shared_components"], 0)

    def test_linkage_transitive(self):
        rows = [
            {"ID": f"1_1_{rec}_{i}_1", "duration": 25, "speaker_id": float(s)}
            for i, (rec, s) in enumerate([(1, 1), (2, 1), (2, 2), (3, 2), (4, 3)])
        ]
        selected = {}
        counts = groups(rows, {0}, selected)
        self.assertEqual(list(selected), [4])
        self.assertEqual(counts["reasons"]["linked"], 2)

    def test_align(self):
        self.assertEqual(align(["a", "b"], ["a", "b", "a"]), {-3: "insertions"})
        self.assertEqual(align(["nunca"], []), {0: "deletions"})
        self.assertEqual(
            align([], ["um", "dois"]), {-1: "insertions", -2: "insertions"}
        )
        stats = measure("Não era Lisboa em 1999.", [{"text": "Já era lisboa em 1990"}])
        self.assertEqual(stats["edits"], 2)
        self.assertEqual(stats["negation_errors"], 1)
        self.assertEqual(stats["number_errors"], 1)
        self.assertEqual(stats["capitalized_errors"], 0)
        self.assertEqual(stats["words"], 5)

    def test_transcripts(self):
        path = HERE / "results/m01-falar.json"
        data = json.loads(path.read_text())
        pin = data["receipt"]
        self.assertEqual(pin["adapter"], digest(HERE / "falar_mcp.py"))
        self.assertEqual(pin["scorer"], digest(HERE / "falar_score.py"))
        self.assertEqual(pin["inputs"], digest(HERE / "falar-inputs.json"))
        self.assertEqual(data["clips"], 223)
        self.assertLess(data["case_max"], pin["case_seconds"])
        for stats in data["methods"].values():
            self.assertEqual(sum(stats["statuses"].values()), data["clips"])
            self.assertEqual(stats["traced"], stats["statuses"].get("ok", 0))
            self.assertAlmostEqual(stats["wer"], stats["edits"] / stats["words"])
            self.assertAlmostEqual(
                stats["false_positives_per_hour"], stats["fp"] * 3600 / data["seconds"]
            )
            self.assertGreater(stats["p50"], 0)
            self.assertGreaterEqual(stats["p95"], stats["p50"])
        for key, row in data["parity"].items():
            self.assertEqual(row["cases"], 223 if key == "alone" else 23)
            self.assertLessEqual(row["agreed"], row["cases"])

    def test_second_portuguese_source(self):
        data = json.loads((HERE / "results/m01-coraa.json").read_text())
        self.assertEqual(
            data["receipt"], json.loads((HERE / "coraa-plan.json").read_text())
        )
        self.assertEqual(data["matches_falar"], 0)
        self.assertEqual(data["distinct_audio"], 326)
        self.assertEqual(data["receipt"]["recordings"], 67)
        for key, edits in (
            ("whisper-base.adaptive", 2076),
            ("whisper-base.fixed", 3376),
            ("whisper-small.adaptive", 1758),
            ("whisper-small.fixed", 1767),
        ):
            row = data["methods"][key]
            self.assertEqual(row["traced"], 325)
            self.assertEqual(row["failures"], {"empty_result": 1})
            self.assertEqual(row["audits"], 33)
            self.assertEqual(
                row["all_exact"], 32 if key == "whisper-base.adaptive" else 33
            )
            self.assertAlmostEqual(row["wer"], edits / 5731)
        for k, (correct, accepted) in {
            "number": (69, 106),
            "negation": (61, 70),
        }.items():
            stats = data["sequences"][k]["agree.adaptive"]
            self.assertEqual(stats["correct"], correct)
            self.assertEqual(stats["accepted"], accepted)
            self.assertAlmostEqual(stats["precision"], correct / accepted)

    def test_speech_repetition(self):
        loops = json.loads((HERE / "results/m01-loops.json").read_text())
        for name, sha in loops["sources"].items():
            self.assertEqual(digest(HERE / "results" / name), sha)
        self.assertEqual(loops["adapter"], digest(HERE / "speech_loops.py"))
        archived = HERE / "archive/speech_quality.py.txt"
        active = HERE.parent / "src/model_pool_mcp/speech_quality.py"
        self.assertEqual(loops["guard"], digest(archived))
        self.assertEqual(
            archived.read_bytes().split(b"def rapid_repetition", 1)[1],
            active.read_bytes().split(b"def rapid_repetition", 1)[1],
        )
        current = json.loads((HERE / "results/m01-loops-rows.json").read_text())
        self.assertEqual(current, {**loops, "guard": digest(active)})
        row = loops["coraa"]["whisper-base.fixed"]
        self.assertEqual(row["rejected"], 8)
        self.assertEqual(row["rejected_insertions"], 1250)
        self.assertAlmostEqual(
            row["wer_empty_for_rejection"], (3376 - 1318 + 145) / 5731
        )
        self.assertEqual(loops["ami"], {"clips": 935, "nonempty": 930, "flagged": 1})
        replay = json.loads((HERE / "results/m01-guard.json").read_text())
        self.assertEqual(
            replay["receipt"]["review"], digest(HERE / "results/m01-loops.json")
        )
        self.assertEqual(
            replay["receipt"]["adapter"], digest(HERE / "speech_guard_replay.py")
        )
        self.assertEqual(
            replay["counts"],
            {"abstain": 8, "flags_refused": 8, "ok": 8, "unchanged": 8},
        )
