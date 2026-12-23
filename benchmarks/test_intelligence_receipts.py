"""Reconcile published totals, independent trials and explicit abstentions."""

import json
import re
import unittest
from pathlib import Path

from benchmarks import (
    campaign_report,
    source_questions,
    source_requirements,
    stratified_sources,
)

HERE = Path(__file__).parent


def read(name):
    value = (HERE / "results" / f"{name}.json").read_text()
    if any(
        secret in value.lower()
        for secret in (
            "/home/",
            "password=",
            "postgres://",
            "postgresql://",
            "file_ref",
            "local:",
        )
    ):
        raise ValueError("Unexpected local disclosure")
    return json.loads(value)


class PublicReceipts(unittest.TestCase):
    def test_matched_answerability_control(self):
        trial = read("answerability-v1")
        self.assertEqual(trial["calls"], 4808)
        self.assertEqual(trial["search_stdio"]["n"], trial["calls"])
        self.assertEqual(trial["rerank_comparisons"], 52)
        quotes = read("extractive-review-v1")
        self.assertEqual(quotes["calls"], trial["calls"])
        self.assertEqual(quotes["pairs_scored"], 9225)
        self.assertEqual(quotes["scope"], "client_review_only")
        for result in quotes["summary"]:
            (contact,) = [
                r
                for r in trial["summary"]
                if r["method"] == "contact"
                and (r["language"], r["split"]) == (result["language"], result["split"])
            ]
            self.assertEqual(result["positive_contact"], contact["positive_contact"])
            self.assertEqual(result["negative_contact"], contact["false_contact"])
            self.assertEqual(result["available_spans"], contact["correct_span"])
            self.assertLessEqual(result["exact"], result["overlap"])
            self.assertLessEqual(result["overlap"], result["positive_accept"])
        for language in ("pt", "en"):
            subset = [r for r in trial["summary"] if r["language"] == language]
            self.assertEqual(len(subset), 10)
            self.assertEqual(
                sum(r["pairs"] for r in subset if r["method"] == "contact") * 4,
                trial["calls"],
            )
            for row in subset:
                self.assertLessEqual(row["correct_span"], row["positive_contact"])
                self.assertLessEqual(row["reranked_first"], row["correct_span"])
                self.assertLessEqual(row["lexical_first"], row["correct_span"])
                if row["split"] == "calibration" and row["method"] == "rerank":
                    self.assertLessEqual(row["false_contact"], row["pairs"] // 50)
                if row["split"] == "test":
                    self.assertFalse(
                        row["false_contact"] <= row["pairs"] * 0.05
                        and row["correct_span"] >= row["pairs"] * 0.25
                    )

    def test_paired_ner_mentions_and_separate_embedding_spaces(self):
        trial = read("uner-entities-v1")["languages"]
        counts = {"pt": 1099, "en": 1075}
        spans = 0
        for lang, group in trial.items():
            spans += group["projected"]["checked_spans"]
            for name, result in group.items():
                if name == "projected":
                    continue
                score = result["typed"]
                self.assertEqual(score["reference"], counts[lang])
                self.assertAlmostEqual(
                    2 * score["matches"] / (score["reference"] + score["predicted"]),
                    score["f1"],
                    places=5,
                )
        self.assertEqual(spans, 117)
        search = read("uner-retrieval-v1")
        self.assertEqual((search["calls"], search["projected_rows"]), (8000, 4000))
        self.assertEqual(search["rejected_mismatches"], 3)
        spaces = [c["space"] for c in search["projection"].values()]
        self.assertEqual({s["dimension"] for s in spaces}, {384})
        self.assertEqual(len({s["representation_id"] for s in spaces}), 2)
        for lang in counts:
            results = {
                s["method"]: s for s in search["summary"] if s["from_language"] == lang
            }
            self.assertEqual(len(results), 5)
            self.assertEqual(results["dual"]["recall"], 1)
            for row in results.values():
                self.assertEqual(row["n"], 1000)
                self.assertEqual(
                    row["hit_one"] - results["prefix"]["hit_one"],
                    row["gained"] - row["lost"],
                )
                self.assertAlmostEqual(row["precision"] * search["k"], row["recall"])

    def test_complete_replays_on_same_public_projections(self):
        report = read("generic-multimodal-v2")
        retrieval = report["retrieval"]
        indexes = retrieval["providers"]
        self.assertEqual(sum(r["rows"] for r in indexes.values()), 2845)
        self.assertEqual(
            sum(r["rows"] * r["dimension"] for r in indexes.values()), 1088280
        )
        self.assertTrue(
            all(r["select_only"] and r["provenance_checked"] for r in indexes.values())
        )
        self.assertEqual(retrieval["boundaries"]["mismatch_rejections"], 5)
        self.assertEqual(set(retrieval["environments"]), {"existing", "disposable"})
        self.assertEqual(
            retrieval["claims"]["citations"]["contradiction"],
            {"matching_labelled_reference": 3, "total": 35},
        )
        grid = report["grid"]
        self.assertEqual(sum(grid["status"].values()), grid["cases"])
        self.assertEqual(sum(grid["reasons"].values()), grid["status"]["abstained"])
        self.assertEqual(grid["matched"], grid["expected"])

    def test_disjoint_source_audio_projections_match_reference(self):
        trial = read("acoustic-disjoint-v1")
        service = read("acoustic-service-v1")
        self.assertEqual(trial["manifest_sha256"], service["manifest_sha256"])
        self.assertEqual(trial["calls"], service["searches"])
        self.assertEqual(service["rejected"], 5)
        self.assertEqual(service["different_top_three"], 0)
        self.assertEqual(service["verified_float32_values"], 50 * (512 + 58))
        self.assertEqual(
            campaign_report.without_timings(trial["summary"]),
            campaign_report.without_timings(service["summary"]),
        )
        for row in trial["summary"]:
            self.assertEqual(sum(row["by_group"]), row["hit_one_count"])
            self.assertAlmostEqual(row["hit_one_count"] / row["n"], row["hit_one"])

    def test_source_questions_recompute_from_observations(self):
        for name, module, count in (
            ("source-questions-v1", source_questions, 40),
            ("source-selection-v1", stratified_sources, 40),
            ("source-requirements-v1", source_requirements, 96),
        ):
            receipt = read(name)
            self.assertEqual(receipt["calls"], count)
            self.assertEqual(len(receipt["cases"]), count)
            self.assertEqual(module.summary(receipt["cases"]), receipt["summary"])
            for case in receipt["cases"]:
                if any(s != "matched" for s in case.get("requirements", [])):
                    self.assertTrue(case["abstained"])

    def test_metrics_dont_disguise_document_only_hits_or_omitted_cases(self):
        for name, n, total in (
            ("hotpot-pilot-v1", 200, 475),
            ("hotpot-links-v1", 400, 957),
        ):
            report = read(name)
            all_rows = [s for s in report["summary"] if s["type"] == "all"]
            baseline = next(s for s in all_rows if s["arm"] == "dense")
            for row in all_rows:
                parts = [
                    s
                    for s in report["summary"]
                    if s["arm"] == row["arm"] and s["type"] != "all"
                ]
                for key in (
                    "n",
                    "complete",
                    "documents_complete",
                    "sentences",
                    "sentences_covered",
                ):
                    self.assertEqual(row[key], sum(p[key] for p in parts))
                self.assertEqual((row["n"], row["sentences"]), (n, total))
                self.assertLessEqual(row["complete"], row["documents_complete"])
                self.assertEqual(
                    row["complete"] - baseline["complete"],
                    row["complete_gained_vs_dense"] - row["complete_lost_vs_dense"],
                )

    def test_table_context_matrices_are_complete(self):
        rows = [
            read(name)
            for name in ("tatqa-dev-v1", "tatqa-mapped-v1", "tatqa-context-v1")
        ]
        self.assertEqual(sum(r["calls"] for r in rows), 26698)
        self.assertEqual(sum(r["questions"] for r in rows), 5006)
        for group in rows:
            self.assertEqual(
                sum(s["n"] for s in group["summary"] if s["type"] == "all"),
                group["calls"],
            )
            for row in group["summary"]:
                self.assertLessEqual(row["limited"], row["complete"])
                self.assertLessEqual(row["limited_chars"], group["character_budget"])

    def test_reports_link_to_local_receipts_and_no_private_assets(self):
        for name in (
            "complex-report",
            "generic-multimodal-report",
            "reproduce-intelligence",
        ):
            filename = HERE / (name + ".md")
            contents = filename.read_text()
            self.assertNotIn("/home/", contents)
            for link in re.findall(r"\]\(([^)]+)\)", contents):
                if link.startswith("https://"):
                    continue
                target = link.split("#", 1)[0]
                self.assertTrue((filename.parent / target).is_file(), link)
                if target.startswith("results/"):
                    read(Path(target).stem)
