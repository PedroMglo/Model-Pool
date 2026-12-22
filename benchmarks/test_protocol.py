"""Offline regression checks for the benchmark harness, without model or data access."""

import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from check import VERSION, verify
from nab_dev import robust, score, suppress


class Protocol(unittest.TestCase):
    def test_inventory(self):
        rows = verify()
        self.assertEqual(len(rows), 27)
        self.assertIn("capacity_plan", rows["Q01"])

    def test_change_rejected_even_with_new_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = shutil.copytree(VERSION, Path(tmp) / "v1")
            (root / "desafios.md").write_text("Q02")
            with self.assertRaisesRegex(ValueError, "desafios"):
                verify(root)
            (root / "SHA256SUMS").write_text("")
            with self.assertRaisesRegex(ValueError, "Selo"):
                verify(root)

    def test_cooldown_and_zero_mad(self):
        self.assertEqual(suppress([True] * 26, 11), [0, 12, 24])
        self.assertTrue(robust([5] * 288, 6))
        self.assertFalse(robust([5] * 288, 5))

    def test_window_endpoints_repeats_and_misses(self):
        times = [datetime(2020, 1, 1) + timedelta(minutes=i * 5) for i in range(10)]
        windows = [(times[a], times[b]) for a, b in [(1, 3), (4, 5), (7, 8)]]
        report = score(times, windows, [0, 1, 2, 5])
        self.assertEqual(report["repeats"], 1)
        self.assertEqual(report["delay_s"], [0, 300])
        self.assertEqual(report["f1"], 2 / 3)
        self.assertEqual(report["fp"], 1)
        self.assertEqual(report["fn"], 1)
        self.assertIsNone(score(times, [], [])["f1"])
        with self.assertRaisesRegex(ValueError, "sobrepostas"):
            score(times, [windows[0], windows[0]], [])

    def test_elapsed_time_counts_gaps_and_duplicate_times(self):
        start = datetime(2020, 1, 1)
        times = [start, start, start + timedelta(minutes=1435)]
        self.assertEqual(score(times, [], [0])["false_per_day"], 1)

    def test_status_uses_sealed_ids(self):
        from campaign import HERE, campaign, markdown

        report = campaign()
        self.assertEqual(len(report["challenges"]), 27)
        self.assertEqual(report["challenges"]["C01"]["evidence"], [])
        self.assertEqual(report["challenges"]["C01"]["state"], "reserva")
        self.assertEqual((HERE / "status.md").read_text(), markdown(report))

    def test_private_counts_deduplicate_resumed_outputs(self):
        from campaign import local_counts

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, n in (("initial", 2), ("resume", 5)):
                work = root / "v1/Q05" / ("replication-" + name)
                work.mkdir(parents=True)
                (work / "results-0.jsonl").write_text("private\n" * n + "partial")
                images = root / "v1/M02" / ("detect-" + name)
                images.mkdir(parents=True)
                (images / "000000000001.jpg.json").write_text("private")
                (images / "freeze.json").write_text("private")
            self.assertEqual(
                local_counts(root),
                {
                    "M02": {"written": 1, "total": 5000},
                    "Q05": {"written": 5, "total": 102520},
                },
            )

    def test_supplement_counts_exclude_incomplete_and_unknown_files(self):
        from campaign import local_counts

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, valid, extra in (
                ("R02/multinerd/predictions", "00128.json", "00001.json"),
                ("belebele/retrieval", "por-47.json", "por-48.json"),
                ("belebele/peers", "eng-191.json", "eng-192.json"),
                ("faquad/predictions", "62.json", "63.json"),
                ("pt-image-ir/titles", "79.json", "80.json"),
                ("squad/support", "47.json", "48.json"),
                ("squad/global", "95.json", "96.json"),
                ("squad/cap", "47.json", "48.json"),
                ("sciq/predictions", "0999.json", "1000.json"),
                ("cqa-english/predictions", "1569.json", "1570.json"),
                ("cqa-android/vectors", "2963.json", "2964.json"),
                ("banking77/vectors", "1637.json", "1638.json"),
                ("clinc_oos/vectors", "2595.json", "2596.json"),
                ("minds/vectors", "291.json", "292.json"),
                ("hint3/single", "237.json", "238.json"),
                ("hint3/team", "237.json", "238.json"),
            ):
                work = root / "v1" / name
                work.mkdir(parents=True)
                (work / valid).write_text("private")
                (work / extra).write_text("ignore")
                (work / "seal").write_text("ignore")
                (work / "00000.json").touch()
                (work / "por-00.json").symlink_to(work / valid)
                (work / "eng-000.json").mkdir()
            self.assertEqual(
                local_counts(root),
                {
                    "R02_multinerd": {"written": 1, "total": 140},
                    "passage": {"written": 1, "total": 96},
                    "peer_passages": {"written": 1, "total": 384},
                    "faquad": {"written": 1, "total": 63},
                    "article_titles": {"written": 1, "total": 80},
                    "support": {"written": 1, "total": 48},
                    "global_search": {"written": 1, "total": 96},
                    "article_cap": {"written": 1, "total": 48},
                    "sciq": {"written": 1, "total": 1000},
                    "cqa_english": {"written": 1, "total": 1570},
                    "cqa_android_batches": {"written": 1, "total": 2964},
                    "banking_batches": {"written": 1, "total": 1638},
                    "clinc_batches": {"written": 1, "total": 2596},
                    "minds_batches": {"written": 1, "total": 292},
                    "hint_single_batches": {"written": 1, "total": 238},
                    "hint_team_batches": {"written": 1, "total": 238},
                },
            )

    def test_agent_inventory_has_no_execution_claim(self):
        import json

        from check import HERE, LOCK, digest

        report = json.loads((HERE / "agent-files.json").read_text())
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(report["adapter"], digest(HERE / "agent_inventory.py"))
        self.assertEqual(report["tree_validator"], digest(HERE / "media_inventory.py"))
        self.assertEqual(report["executed"], 0)
        files = list(report["P02"]["files"].values())
        self.assertEqual(sum(f["declared"] for f in files), 0)
        self.assertEqual(sum(f["counted"] for f in files), report["P02"]["unique"])
        self.assertEqual(sum(f["primary_candidates"] for f in files), 12)
        self.assertEqual(sum(f["other_distraction_services"] for f in files), 12)
        for key in ("levels", "categories"):
            self.assertEqual(sum(report["P03"][key].values()), report["P03"]["tasks"])
