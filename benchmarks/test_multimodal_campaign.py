"""Small, offline checks for the qualification clients and scoring rules."""

import importlib.util
import io
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from benchmarks import campaign_report as publish
from benchmarks import citation_retrieval as citation
from benchmarks import crossmodal_images as vision
from benchmarks import paired_documents as docs
from benchmarks import parallel_qa as qa
from benchmarks import public_retrieval_campaign as campaign


class PublicScoringTests(unittest.TestCase):
    def test_operator_separates_disposable_and_existing_database_settings(self):
        opts = ["--folder", "corpus", "--output", "receipt"]
        fixture = campaign.parse_args([*opts, "--fixture"])
        self.assertEqual(fixture.expected_database, "model_pool_fixture")
        self.assertFalse(fixture.create_new_fixture_tables)
        self.assertFalse(fixture.create_new_with_admin_file)
        for conflict in (
            ["--fixture", "--reader-dsn-file", "reader"],
            ["--fixture", "--expected-database", "database"],
            ["--fixture", "--create-new-with-admin-file", "writer"],
            ["--reader-dsn-file", "reader"],
            [
                "--reader-dsn-file",
                "reader",
                "--expected-database",
                "db",
                "--create-new-fixture-tables",
            ],
        ):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                campaign.parse_args([*opts, *conflict])

    def test_only_first_occurrence_of_each_parent_counts(self):
        scores = qa.scoring(["a", "a", "b", "a"], ["a", "b"], 4)
        self.assertEqual(scores["recall"], 1)
        self.assertEqual(scores["precision"], 0.5)
        self.assertEqual(scores["distinct_documents"], 2)
        self.assertLess(scores["ndcg"], 1)
        self.assertEqual(qa.scoring([], ["missing"], 4)["recall"], 0)

    def test_gate_requires_both_first_positions(self):
        def hit(parent, channel, position=1):
            return {
                "candidate": {"source": {"parent_id": parent}},
                "source_ranks": [{"channel": channel, "position": position}],
            }

        a = hit("intro", "dense")
        self.assertTrue(qa.consensus([a, hit("intro", "lexical")]))
        self.assertFalse(qa.consensus([a]))
        self.assertFalse(qa.consensus([a, hit("intro", "lexical", 2)]))
        self.assertFalse(qa.consensus([a, hit("index", "lexical")]))

    def test_cross_language_queries_leave_query_vector_unchanged(self):
        pt = {
            "query": "Qual?",
            "query_vector": {"revision": "fixture"},
            "language": "pt",
        }
        dense = qa.route(pt, "dense", cross=True)
        self.assertEqual(dense["filters"]["metadata"]["language"], "en")
        self.assertEqual(dense["vector"], pt["query_vector"])
        self.assertNotIn("vector", qa.route(pt, "lexical"))

    def test_compare_only_common_queries_and_charge_failed_arms(self):
        def row(arm, id, found, ms):
            return {"id": id, "arm": arm, "recall": found, "elapsed_ms": ms}

        rows = [
            row("a", "a1", 0, 10),
            row("a", "a2", 1, 15),
            row("a", "a3", 1, 13),
            row("b", "a1", 1, 25),
            row("b", "a2", 0, 55),
        ]
        summary = publish.paired(rows, "a", "b")
        self.assertEqual(summary["n"], 2)
        self.assertEqual((summary["gained"], summary["lost"]), (1, 1))
        self.assertEqual(summary["extra_ms"]["p50_ms"], 27.5)
        self.assertEqual(summary["extra_ms"]["p95_ms"], 40)
        with self.assertRaises(ValueError):
            publish.paired([*rows, rows[0]], "a", "b")
        with self.assertRaises(ValueError):
            publish.paired(rows, "a", "absent")

    def test_each_localisation_consumes_a_single_box(self):
        region = [0, 0, 1, 1]
        prediction = {"box": region, "score": 0.8, "label": "bowl"}
        summary = vision.boxes(
            {
                "sample": {
                    "label": "bowl",
                    "boxes": [region],
                    "predictions": [
                        prediction,
                        prediction,
                        {**prediction, "label": "bed"},
                    ],
                    "detector_empty": False,
                }
            }
        )
        self.assertEqual(summary["localized"], 1)
        self.assertEqual(summary["precision"], 1 / 3)
        self.assertEqual(summary["recall"], 1)
        self.assertEqual(vision.overlap([0, 0, 1, 0.5], region), 0.5)

    def test_reject_bad_citations_including_unsound_checks(self):
        case = {"id": "claim", "query": "Test", "reference": "x", "label": "CONTRADICT"}
        controls = citation.review_claims(case, {"x": "Source"})
        self.assertNotIn("citations", controls[0])
        self.assertEqual(controls[1]["citations"][0]["quote"], "Source")
        base = {
            "status": "contradictory_evidence",
            "support": [],
            "contradiction": ["y"],
            "checks": [{}],
        }

        def control(state):
            return {
                "status": "insufficient_evidence",
                "checks": [{}] if state == "matched" else [],
                "citations": [{"status": state}],
            }

        result = {
            "claims": [
                base,
                control("matched"),
                control("quote_mismatch"),
                control("revision_mismatch"),
            ],
            "hits": [{"candidate": {"id": "x"}}],
        }
        row = citation.score_checks(case, result)
        self.assertEqual(row["rejected_controls"], 2)
        self.assertFalse(row["has_gold_contradiction"])
        self.assertEqual(
            citation.decisions([row], "predicted")["CONTRADICT"]["matched"], 1
        )
        result["claims"][-1]["checks"].append({})
        with self.assertRaises(ValueError):
            citation.score_checks(case, result)

    def test_run_comparison_preserves_case_information(self):
        row = {
            "elapsed_ms": 1,
            "claim_cases": [{"case": "1", "predicted": "x", "nli_ms": 33}],
            "resources": {"samples": 1},
        }
        self.assertEqual(
            publish.without_timings(row),
            {"claim_cases": [{"case": "1", "predicted": "x"}]},
        )
        with self.assertRaises(ValueError):
            publish.compare_runs({"sample": True}, {})
        with self.assertRaises(ValueError):
            publish.compare_audio({"batched": True}, {"batched": True})

    def test_differing_audio_provenance_never_counts_as_equivalence(self):
        data = {
            "entries": {"windows": [{"item": "x"}]},
            "queries": [],
            "labels": {},
            "manifest_sha256": {},
            "reference": [{"ranked": ["x"], "elapsed_ms": 4}],
            "batched": False,
        }
        other = {**data, "batched": True}
        self.assertEqual(publish.compare_audio(data, other)["index"], 1)
        with self.assertRaises(ValueError):
            publish.compare_audio(data, {**other, "reference": [{"ranked": ["other"]}]})
        with self.assertRaises(ValueError):
            publish.compare_audio(
                data, {**other, "entries": {"windows": [{"item": "y"}]}}
            )


class PrivateAgreementTests(unittest.TestCase):
    def test_exact_duplicate_without_filename_decisions(self):
        with ZipFile(io.BytesIO(), "w") as archive:
            archive.writestr("a/image.JPG", b"same")
            archive.writestr("b/name.jpg", b"same")
            archive.writestr("a/name.jpg", b"other")
            archive.writestr("ignored.txt", b"omitted")
            inventory, duplicates = docs.inventory(archive)
            self.assertEqual((len(inventory), duplicates), (2, 1))
            self.assertTrue(all(len(key) == 64 for key in inventory))
            with patch.object(docs, "MAX_TOTAL", 8), self.assertRaises(ValueError):
                docs.inventory(archive)

    def test_empty_baseline_is_undefined(self):
        from collections import Counter

        self.assertIsNone(docs.aggregate(Counter())["cer_distance"])
        self.assertEqual(docs.normalized("  A\u0301GUA\t DOCE\n"), "água doce")

    @unittest.skipUnless(
        importlib.util.find_spec("rapidfuzz"), "optional distance package"
    )
    def test_word_order_and_duplicate_counts_are_independent(self):
        same = docs.agreement("água e sal", "sal e água")
        self.assertEqual(same["shared"], 3)
        self.assertEqual(same["word_edits"], 2)
        self.assertEqual(docs.agreement("sal sal", "sal")["shared"], 1)
        self.assertNotIn("água", str(same))


if __name__ == "__main__":
    unittest.main()
