"""Audit paired image retrieval without exposing images or stored vectors."""

import unittest
from unittest.mock import patch

import additional_records as ledger
import image_index_resume as resume
import image_index_score as score


class IndexStudy(unittest.TestCase):
    def test_ranking_ties_and_no_self(self):
        labels = [{"cat"}, set(), {"cat"}, {"cat"}]
        rankings = score.ranks(0, labels, [[1.0, 0.9, 0.2, 0.2]])
        self.assertEqual(rankings["labels"], [2, 3])
        self.assertEqual(rankings["clip"], [1, 2, 3])
        self.assertEqual(rankings["rerank"], [2, 3, 1])
        self.assertEqual(rankings["rrf"], [2, 3, 1])
        for ranking in rankings.values():
            self.assertNotIn(0, ranking)
        self.assertEqual(score.overlap(set(), set()), 0)

    def test_absence_of_relevant_images(self):
        result = score.evaluate([set()], [[None]], [{"cat"}])
        self.assertEqual(result["no_relevant"], 1)
        for row in result["methods"].values():
            self.assertEqual(row["ndcg10"], 0)
            self.assertIsNone(row["conditional_ndcg10"])
            self.assertEqual(row["answered"], 0)
            self.assertIsNone(row["precision"])

    def test_interrupted_case_counted_once(self):
        rows = list(ledger.image_index())
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row.scope.split, "replay")
            self.assertIn("missing_cost", row.blockers())
            self.assertIsNone(row.resources.total_ms)
            self.assertEqual(row.cases, 256)
            expected = 1 if row.scope.capability == "embed_image" else 2
            self.assertEqual(row.decisions.failures, expected)
            self.assertEqual(row.decisions.traced, 256 - expected)
            self.assertEqual(row.score, (256 - expected) / 256)
            self.assertIsNone(row.decisions.precision)

    def test_unknown_load_permission(self):
        refusal = {
            "status": "error",
            "error": {"code": "empty_result"},
            "execution": {"models_loaded": None, "generative_calls": 0},
        }
        obs = resume.extract(refusal, "embed_image", {})
        self.assertTrue(obs["loads_unknown"])
        for bad in (
            {"status": "ok"},
            {"result": {"vector": [1]}},
            {"execution": {"models_loaded": None, "generative_calls": 1}},
        ):
            with self.assertRaises(ValueError):
                resume.extract({**refusal, **bad}, "embed_image", {})

    def test_paired_aggregates(self):
        data = ledger.read(ledger.RESULTS / "image-index.json")
        for track, missing in (("all", 7), ("without_person", 9)):
            result = data["scores"][track]
            self.assertEqual(result["queries"], 256)
            self.assertEqual(result["no_relevant"], missing)
            methods = result["methods"]
            clip = methods["clip"]["overlap_hits"]
            self.assertEqual(set(methods), set(score.METHODS))
            for row in methods.values():
                hits = clip + row["gained"] - row["lost"]
                self.assertEqual(row["overlap_hits"], hits)
                self.assertEqual(row["shared_errors"], 256 - clip - row["gained"])
                self.assertAlmostEqual(
                    row["conditional_ndcg10"] * (256 - missing), row["ndcg10"] * 256
                )
                self.assertEqual(row["precision"], hits / row["answered"])
            for counts in result["against_clip"].values():
                self.assertEqual(sum(counts.values()), 256)

    def test_reject_incomplete_evidence(self):
        original = ledger.read
        for changes in (
            {"seconds": 0},
            {"measured": 256},
            {"successful": 256},
            {"parity": [4, 3, 4]},
        ):
            data = original(ledger.RESULTS / "image-index.json")
            data["resources"]["embed_image"].update(changes)
            with (
                patch.object(
                    ledger,
                    "read",
                    side_effect=lambda path, data=data: (
                        data if path.name == "image-index.json" else original(path)
                    ),
                ),
                self.assertRaises(ValueError),
            ):
                list(ledger.image_index())
