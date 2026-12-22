"""Audit document manifests, totals and denominators without private material."""

import json
import unittest

from check import HERE, LOCK, digest
from olm_score import interval, summarize


def read(name):
    return json.loads((HERE / name).read_text())


class Documents(unittest.TestCase):
    def test_paired_results(self):
        for variant in ["ocr", "structure"]:
            path = HERE / f"results/d01-{variant}-delta.json"
            if variant == "structure" and not path.exists():
                continue
            report = json.loads(path.read_text())
            self.assertEqual(report["adapter"], digest(HERE / "olm_delta.py"))
            for arm, outcome in [
                (report["control"], "lost"),
                (report["candidate"], "gained"),
            ]:
                source = HERE / "results" / ("d01-" + arm.replace("_", "-") + ".json")
                self.assertEqual(report["sources"][arm], digest(source))
                groups = json.loads(source.read_text())["groups"]
                self.assertEqual(groups.keys(), report["groups"].keys())
                for key, counts in report["groups"].items():
                    base = groups[key][arm]
                    self.assertEqual(counts["checks"], base["checks"])
                    self.assertEqual(
                        counts["both_correct"] + counts[outcome], base["correct"]
                    )
                    self.assertEqual(
                        sum(
                            counts[k]
                            for k in ("both_correct", "both_missed", "gained", "lost")
                        ),
                        base["checks"],
                    )

    def test_native_control_and_missing(self):
        pages = [
            {"text": "abc", "method": "pdfium_text"},
            {"text": "text", "method": "tesseract"},
            {"text": " ", "method": None},
        ]
        checks = [
            [("baseline", True)],
            [("present", True), ("absent", False)],
            [("absent", True)],
        ]
        direct = summarize(checks, pages, False)
        native = summarize(checks, pages, True)
        self.assertEqual(direct["rate"], 0.5)
        self.assertEqual(native["rate"], 0.25)
        self.assertEqual(direct["empty"], 1)
        self.assertEqual(native["empty"], 2)
        self.assertEqual(interval([(1, 2)] * 5), [0.5, 0.5])

    def test_mmlong(self):
        record = read("mmlong-files.json")
        self.assertEqual(record["lock"], LOCK)
        self.assertEqual(record["adapter"], digest(HERE / "mmlong_inventory.py"))
        self.assertEqual(record["questions"], 1091)
        self.assertEqual(record["documents"], 135)
        keys = set(record["pdf_sha256"])
        self.assertEqual(len(keys), record["unique_pdfs"])
        self.assertEqual(sum(record["multiplicity"].get(k, 1) for k in keys), 135)
        self.assertEqual(record["unique_questions"], 1090)

    def test_olm(self):
        spec = read("olm-files.json")
        self.assertEqual(spec["lock"], LOCK)
        self.assertEqual(spec["adapter"], digest(HERE / "olm_inventory.py"))
        self.assertEqual(
            len({h for g in spec["groups"].values() for h in g["pdf_sha256"]}), 1403
        )
        primary = read("results/d01-read-page.json")
        for arm in ("read_page", "ocr", "analyze_document"):
            source = HERE / "results" / ("d01-" + arm.replace("_", "-") + ".json")
            if not source.exists():
                continue
            report = json.loads(source.read_text())
            pin = report["receipt"]
            self.assertEqual(pin["arm"], arm)
            self.assertEqual(pin["lock"], LOCK)
            self.assertEqual(pin["inventory"], digest(HERE / "olm-files.json"))
            for k in (
                "engine",
                "pins",
                "policy",
                "case_seconds",
                "tesseract",
                "transport",
            ):
                self.assertEqual(primary["receipt"][k], pin[k])
            self.assertEqual(report["scorer"], digest(HERE / "olm_score.py"))
            self.assertEqual(report["groups"].keys(), spec["groups"].keys())
            calls = report["calls"]
            self.assertEqual(sum(calls["statuses"].values()), 1403)
            self.assertGreaterEqual(calls["traced"], calls["statuses"].get("ok", 0))
            self.assertLess(calls["seconds"]["max_case"], pin["arm_seconds"])
            if arm != "read_page":
                self.assertEqual(pin["adapter"], digest(HERE / "olm_review.py"))
            else:
                self.assertEqual(
                    pin["adapter"],
                    "eba971de36bdb436105ae3d282784b0c77b037f844d0ccb8e74d4e65332d27ae",
                )
                self.assertEqual(calls["parity"]["cli"]["equal"], 15)
            for key, rows in report["groups"].items():
                group = spec["groups"][key]
                self.assertIn(arm, rows)
                for data in rows.values():
                    self.assertEqual(data["pdfs"], group["documents"])
                    counts = dict(group["properties"])
                    counts["baseline"] = (
                        counts.get("baseline", 0) + group["extra_baselines"]
                    )
                    self.assertEqual(
                        counts, {k: r["checks"] for k, r in data["properties"].items()}
                    )
                    self.assertEqual(data["checks"], sum(counts.values()))
                    self.assertEqual(
                        data["correct"],
                        sum(r["correct"] for r in data["properties"].values()),
                    )
                    self.assertEqual(data["rate"], data["correct"] / data["checks"])
                    self.assertTrue(
                        0 <= data["pdf_interval"][0] <= data["pdf_interval"][1] <= 1
                    )
                if arm == "read_page":
                    self.assertLessEqual(
                        rows["native"]["correct"], rows[arm]["correct"]
                    )
                    self.assertGreaterEqual(rows["native"]["empty"], rows[arm]["empty"])


class LongDocuments(unittest.TestCase):
    def test_page_extraction(self):
        pages = read("results/d03-pages.json")
        self.assertEqual(
            pages["receipt"]["inventory"], digest(HERE / "mmlong-files.json")
        )
        self.assertEqual(pages["receipt"]["adapter"], digest(HERE / "mmlong_pages.py"))
        self.assertEqual(len(pages["counts"]), 133)
        self.assertEqual(sum(pages["counts"].values()), 6289)
        self.assertEqual(sum(pages["statuses"].values()), pages["pages"])
        self.assertEqual(
            sum(pages["methods"].values()) + pages["empty"], pages["pages"]
        )
        self.assertEqual(pages["statuses"]["error"], sum(pages["errors"].values()))

    def test_agreement(self):
        from mmlong_rank import choices

        pages = ["a/1", "a/2", "b/1"]
        hits = [
            {"index": i, "score": 3 - i, "ranks": {"e5-small": i + 1}} for i in range(3)
        ]
        methods = choices(pages, hits, hits)
        self.assertEqual(methods["consensus_three"], pages[:2])
        self.assertEqual(methods["unanimous"], pages[:1])
        self.assertFalse(choices(pages, hits, list(reversed(hits)))["unanimous"])
        hits[1]["score"] = hits[0]["score"]
        self.assertFalse(choices(pages, hits, hits)["consensus_three"])

    def test_metrics_and_unreachable_labels(self):
        from mmlong_score import summarize

        rows = [
            {"shortlist": ["d/1"], "predictions": {"refuse": [], "bm25": ["d/1"]}}
        ] * 4
        result = summarize(
            [("d", pages) for pages in ([], [1], [1, 2], [9])], rows, {"d": 2}
        )
        self.assertEqual(result["invalid_questions"], 1)
        self.assertEqual(result["references"], 4)
        scores = result["groups"]["all"]
        self.assertEqual(scores["bm25"]["precision"], 0.25)
        self.assertEqual(scores["bm25"]["false_answers"], 1)
        self.assertAlmostEqual(scores["bm25"]["f1"], (1 + 2 / 3) / 3)
        self.assertIsNone(scores["refuse"]["precision"])
        self.assertEqual(scores["refuse"]["coverage"], 0)

    def test_long_document_retrieval_and_losses(self):
        from check import HERE, LOCK, digest
        from page_losses import RANK, audit, read

        data = read(RANK)
        losses = read(HERE / "results/d03-losses.json")
        self.assertEqual(losses["protocol"], LOCK)
        self.assertEqual(losses["original"], digest(RANK))
        self.assertEqual(losses["adapter"], digest(HERE / "page_losses.py"))
        stages = losses["stages"]
        self.assertEqual(losses["references"], data["references"])
        self.assertEqual(
            stages["valid"]["found"] + data["invalid_annotations"], data["references"]
        )
        self.assertEqual(stages["shortlist"]["found"], data["in_shortlist"])
        self.assertEqual(
            [
                stages[n]["found"]
                for n in ("valid", "readable", "shortlist", "top8", "top3", "top1")
            ],
            [1574, 1555, 686, 607, 474, 311],
        )
        self.assertEqual(
            sum(data["groups"][n]["bm25"]["n"] for n in ("none", "one", "multiple")),
            1091,
        )
        for name, row in data["groups"]["all"].items():
            self.assertEqual(row["answerable"] + losses["unanswerable"], 1091)
            self.assertEqual(
                row["false_answers"] + row["correct_refusals"], losses["unanswerable"]
            )
            self.assertLessEqual(row["f1"], stages[name]["best_f1"] + 1e-12)
            self.assertLessEqual(row["exact"], stages[name]["all"])
        for name, part in data["paired"].items():
            first, base = name.split("_minus_")
            a, b = (data["groups"]["all"][m] for m in (first, base))
            self.assertEqual(
                a["exact"] - b["exact"], part["new_exact"] - part["lost_exact"]
            )
            self.assertAlmostEqual(a["f1"] - b["f1"], part["answerable_f1"]["delta"])
        self.assertEqual(data["equal"], dict.fromkeys(("en", "pt", "cli"), 11))
        with self.assertRaises(ValueError):
            audit(
                [("doc", [1])],
                [{"shortlist": ["doc/1"], "predictions": {}}],
                set(),
                {"doc": 2},
            )
