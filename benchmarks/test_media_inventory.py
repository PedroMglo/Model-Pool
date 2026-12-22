"""Reconcile published multimedia inputs without the private research store."""

import json
import unittest

from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class Media(unittest.TestCase):
    def test_decoding_repeatability(self):
        trial = read("results/m05-decoding.json")
        pin = trial["receipt"]
        self.assertEqual(pin["source"], digest(HERE / "results/m05-asr.json"))
        self.assertEqual(pin["adapter"], digest(HERE / "ami_parity.py"))
        self.assertEqual(pin["helper"], digest(HERE / "ami_asr.py"))
        self.assertEqual(pin["model"], read("results/m05-asr.json")["receipt"]["model"])
        self.assertEqual(set(trial["groups"]), {"original", "additional"})
        for group in trial["groups"].values():
            self.assertEqual(group["adaptive"]["all_exact"], 4)
            self.assertEqual(group["fixed"]["all_exact"], 7)
            for row in group.values():
                self.assertEqual(row["n"], 7)
                self.assertEqual(row["statuses"], {"ok": 28})
                self.assertGreater(row["words"], 0)
                self.assertGreater(row["seconds"], 0)
                self.assertLessEqual(row["peak_kib"], pin["policy"]["max_mib"] * 1024)
                for kind, counts in row["parity"].items():
                    self.assertEqual(set(counts), {"pt", "en", "cli"})
                    self.assertLessEqual(row["all_" + kind], min(counts.values()))
                    self.assertLessEqual(max(counts.values()), row["n"])

    def test_speech(self):
        manifest = read("falar-inputs.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["inventory"], digest(HERE / "falar-files.json"))
        self.assertEqual(manifest["adapter"], digest(HERE / "falar_audio.py"))
        samples = manifest["samples"]
        self.assertEqual(len(samples), 223)
        self.assertEqual(len({s["component"] for s in samples.values()}), 6)
        self.assertEqual(len({s["sha256"] for s in samples.values()}), 223)
        self.assertTrue(all(0 < s["duration"] <= 300 for s in samples.values()))

    def test_coco(self):
        manifest = read("coco-files.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "coco_inventory.py"))
        entries = manifest["entries"]
        self.assertEqual(len(entries), 5000)
        self.assertEqual(
            len({r["sha256"] for r in entries.values()}), manifest["unique"]
        )
        self.assertEqual(sum(r["images"] for r in manifest["licenses"].values()), 5000)
        for k, r in manifest["licenses"].items():
            self.assertEqual(
                r["images"], sum(str(x["license"]) == k for x in entries.values())
            )

    def test_lectures_video_and_meetings(self):
        manifest = read("media-files.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "media_inventory.py"))
        self.assertEqual(manifest["M03"]["queries"], 1550)
        self.assertEqual(manifest["M03"]["clips"], 1519)
        self.assertEqual(
            manifest["M04"]["types"], {".srt": 20, ".pdf": 21, ".xlsx": 25}
        )
        m = manifest["M05"]
        self.assertEqual(m["shared_participants"], 0)
        self.assertEqual(
            m["participants"], sum(s["participants"] for s in m["splits"].values())
        )
        self.assertEqual(sum(s["meetings"] for s in m["splits"].values()), 137)
        self.assertEqual(sum(s["specific"] for s in m["splits"].values()), 847)

    def test_intervals(self):
        from qmsum_score import compare, selected, spans

        intervals = spans([["0", "1"], ["7", "8"]], 9)
        row = compare(selected(["x/0"], "x", 9), intervals)
        self.assertEqual(row["intersected"], 2)
        self.assertEqual(row["contained"], 1)
        self.assertEqual(row["tp"], 3)
        self.assertAlmostEqual(row["f1"], 0.5)
        with self.assertRaises(ValueError):
            selected(["y/0"], "x", 9)
        with self.assertRaises(ValueError):
            spans([["0", "10"]], 9)

    def test_interruption_preserves_only_lexical_control(self):
        from qmsum_rank import interrupted

        ids = ["meeting/0", "meeting/8"]
        row = interrupted(302, ids)
        self.assertEqual(row["shortlist"], ids)
        self.assertEqual(row["predictions"]["bm25"], ids[:1])
        self.assertIsNone(row["seconds"])
        for method in ("cooperative", "cross", "consensus_three", "e5", "unanimous"):
            self.assertEqual(row["predictions"][method], [])
        for mode in ("cooperative", "rerank"):
            self.assertIsNone(row["costs"][mode]["seconds"])
            self.assertEqual(row["costs"][mode]["status"], "interrupted")

    def test_alignment_and_clock_boundaries(self):
        from ami_asr import FRAMES, windows
        from ami_clock import align
        from ami_retrieval import bucket, shortlist, turns_for

        report = read("results/m05-clock.json")
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(report["inventory"], digest(HERE / "media-files.json"))
        self.assertEqual(report["adapter"], digest(HERE / "ami_clock.py"))
        self.assertEqual(report["helper"], digest(HERE / "media_inventory.py"))
        self.assertEqual(sum(r["turns"] for r in report["splits"].values()), 73379)
        self.assertEqual(sum(r["timed"] for r in report["splits"].values()), 60899)
        self.assertEqual(windows(FRAMES + 1), [(0, FRAMES), (FRAMES, FRAMES + 1)])
        self.assertEqual(windows(FRAMES), [(0, FRAMES)])
        self.assertEqual(bucket(27, 33), 1)
        self.assertEqual(turns_for([[0, 1], None, [30, 33]], [1]), {2})
        self.assertEqual(shortlist([], ["test"]), [[]])
        self.assertEqual(
            shortlist([(7, 8, "fish"), (48, 49, "blue")], ["blue"]), [[1, 0]]
        )
        a, c = align(
            [(1, "Fish, find two places."), (3, "Missing token")],
            [("fish", (1, 2)), ("find", (2, 3)), ("two", (3, 4)), ("token", (7, 8))],
        )
        self.assertEqual(a, {1: [1, 4]})
        self.assertEqual(c, {"tokens": 6, "matched": 4})

    def test_audio_inventory_and_downmix(self):
        from struct import pack

        from ami_asr import downmix, windows

        manifest = read("ami-audio-files.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "ami_mirror.py"))
        self.assertEqual(manifest["inventory"], digest(HERE / "media-files.json"))
        files = manifest["files"]
        self.assertEqual(len(files), 137)
        self.assertEqual(sum(r["channels"] == 2 for r in files.values()), 1)
        self.assertEqual(sum(r["bytes"] for r in files.values()), 8307546285)
        self.assertEqual(sum(len(windows(r["frames"])) for r in files.values()), 935)
        stereo = pack("<6h", 32767, 32767, -32768, -32768, 32767, -32768)
        self.assertEqual(downmix(stereo, 3, 2), pack("<3h", 32767, -32768, -1))
        self.assertEqual(downmix(stereo, 6, 1), stereo)
        with self.assertRaises(ValueError):
            downmix(stereo, 4, 2)

    def test_meeting_ranks(self):
        report = read("results/m05-rank.json")
        self.assertEqual(report["measured"], 846)
        for method in report["methods"].values():
            self.assertEqual(method["statuses"], {"ok": 846, "interrupted": 1})
        self.assertEqual(report["equal"], dict.fromkeys(("pt", "en", "cli"), 9))
        self.assertEqual(report["audits"], 9)
        self.assertLess(report["case_max"], report["receipt"]["case_seconds"])
        sizes = read("media-files.json")["M05"]["splits"]
        for split, result in report["splits"].items():
            pair = result["consensus_minus_bm25_three"]
            self.assertEqual(pair["n"], sizes[split]["specific"])
            self.assertEqual(
                pair["improved"] + pair["worse"] + pair["unchanged"], pair["n"]
            )
            scores = result["scores"]
            self.assertAlmostEqual(
                pair["delta"],
                scores["consensus_three"]["macro_f1"]
                - scores["bm25_three"]["macro_f1"],
            )
            for row in scores.values():
                self.assertEqual(row["queries"], pair["n"])
                self.assertAlmostEqual(
                    row["micro_f1"],
                    2 * row["correct"] / (row["predicted"] + row["relevant"]),
                )
                self.assertLessEqual(row["contained"], row["intersected"])
                self.assertLessEqual(row["intersected"], row["intervals"])

    def test_timed_retrieval(self):
        data = read("results/m05-asr.json")
        self.assertEqual(data["receipt"]["adapter"], digest(HERE / "ami_asr.py"))
        self.assertEqual(data["clock"], digest(HERE / "results/m05-clock.json"))
        self.assertEqual(data["statuses"], {"ok": 930, "empty_result": 5})
        self.assertEqual(data["clips"], 935)
        self.assertEqual(data["first_clips"], 137)
        self.assertEqual(data["audits"], 7)
        self.assertEqual(data["parity"], dict.fromkeys(("pt", "en", "cli"), 4))
        self.assertLess(data["max_meeting_seconds"], data["receipt"]["case_seconds"])
        self.assertLess(data["missing_seconds"], 38)
        for key, n in (("train", 593), ("val", 125), ("test", 129)):
            report = data["splits"][key]
            self.assertEqual(report["invalid_labels"], 0)
            paired = report["asr_minus_supplied"]
            self.assertEqual(
                sum(paired[t] for t in ("improved", "worse", "unchanged")), n
            )
            rows = report["scores"]
            self.assertAlmostEqual(
                paired["delta"], rows["asr"]["macro_f1"] - rows["supplied"]["macro_f1"]
            )
            self.assertEqual(rows["asr"]["relevant"], rows["supplied"]["relevant"])
            for r in rows.values():
                self.assertEqual(r["queries"], n)
                self.assertAlmostEqual(
                    r["micro_f1"], 2 * r["correct"] / (r["predicted"] + r["relevant"])
                )

    def test_equal_context_budgets(self):
        report = read("results/meeting-context.json")
        source = read("results/m05-rank.json")
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(report["source"], digest(HERE / "results/m05-rank.json"))
        self.assertEqual(report["predictions"], source["sealed"])
        self.assertEqual(report["adapter"], digest(HERE / "meeting_context.py"))
        for k, v in report["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        for split, n in [("train", 593), ("val", 125), ("test", 129)]:
            budgets = report["splits"][split]
            self.assertEqual(set(budgets), {"3", "9", "15"})
            for k, v in source["splits"][split]["scores"]["bm25_three"].items():
                self.assertEqual(budgets["3"]["bm25_rank"][k], v)
            for size, methods in budgets.items():
                self.assertEqual(len(methods), 8)
                for row in methods.values():
                    self.assertEqual(row["queries"], n)
                    self.assertLessEqual(
                        row["predicted"], (n - row["empty"]) * int(size) * 8
                    )
                    self.assertLessEqual(row["contained"], row["intersected"])
                    self.assertLessEqual(row["intersected"], row["intervals"])
                    self.assertAlmostEqual(
                        row["micro_f1"],
                        2 * row["correct"] / (row["predicted"] + row["relevant"]),
                    )
                    d = row["delta_vs_rank"]
                    self.assertEqual(d["improved"] + d["worse"] + d["unchanged"], n)
                    self.assertAlmostEqual(
                        d["delta"], row["macro_f1"] - methods["bm25_rank"]["macro_f1"]
                    )
            for name in budgets["3"]:
                for k in ("predicted", "correct", "intersected", "contained"):
                    values = [budgets[str(b)][name][k] for b in (3, 9, 15)]
                    self.assertEqual(sorted(values), values)
