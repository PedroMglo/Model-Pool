"""Scoring and negative controls for the complex, public and local trials."""

import itertools
import json
import unittest
from collections import Counter

from benchmarks import complex_inputs as transfers
from benchmarks import concurrent_evidence as concurrent
from benchmarks import evidence_scope as scope
from benchmarks import multihop as hop
from benchmarks import quantity_evidence as quantities
from benchmarks import reference_following as refs
from benchmarks import report_contexts as contexts
from benchmarks import semantic_segmentation as semantic
from benchmarks import speech_terms
from benchmarks import table_retrieval as tables
from benchmarks import transfer_rules as rules


class QualificationMetrics(unittest.TestCase):
    def test_context_projection_keeps_empty_rows_and_multilingual_cell_offsets(self):
        doc = {
            "table": {"uid": "r", "table": [["€", "100"], ["", ""], ["ácido", "100"]]},
            "paragraphs": [{"order": 7, "text": "Yields €100"}],
            "questions": [
                {
                    "uid": "q",
                    "answer_from": "table-text",
                    "rel_paragraphs": [7],
                    "mapping": {"table": [[2, 1], [2, 1]], "paragraph": {"7": [[7, 11]]}},
                }
            ],
        }
        records, targets = contexts.context(doc, True)
        body = "\n".join(row[-1] for row in records)
        self.assertEqual(body, "€\t100\n\t\nácido\t100\nYields €100")
        target = targets["q"]
        self.assertEqual(target["spans"], [(14, 17), (25, 29)])
        self.assertEqual(target["paragraphs"], [])
        self.assertEqual(target["cells"], 1)
        self.assertFalse(target["table"])
        with self.assertRaises(ValueError):
            contexts.context(doc, False)

    def test_report_budget_counts_overlaps_and_refuses_a_gap(self):
        target = {"spans": [[1, 4]], "table": [[0, 4]], "paragraphs": [[4, 7]]}
        hits = [
            {"text": "ab", "start": 0, "end": 2},
            {"text": "bcd", "start": 1, "end": 4},
            {"text": "defg", "start": 3, "end": 7},
        ]
        self.assertEqual(tables.coverage(hits, target, 8)["complete"], 0)
        self.assertEqual(tables.coverage(hits, target, 9)["complete"], 1)
        self.assertEqual(tables.coverage(hits[::2], target)["spans_met"], 0)
        self.assertEqual(tables.coverage(hits[:2], target)["targets_met"], 2)
        with self.assertRaises(ValueError):
            tables.summarize([], {"q": target}, {})

    def test_exact_unicode_span_coverage_does_not_bridge_gaps_or_sources(self):
        want = ("a", 5, 15)
        self.assertTrue(hop.covered(want, {"a": [(8, 15), (0, 8)]}))
        self.assertTrue(hop.covered(want, {"a": [(0, 9), (6, 16)]}))
        self.assertFalse(hop.covered(want, {"a": [(6, 15)]}))
        self.assertFalse(hop.covered(want, {"a": [(0, 10), (11, 19)], "b": [(0, 20)]}))
        self.assertFalse(hop.covered(want, {}))

    def test_whole_source_and_sentence_coverage_are_separate(self):
        result = hop.assess(
            [{"source": {"source_id": "x"}, "start": 5, "end": 10}], [("x", 4, 10)]
        )
        self.assertEqual(result["documents_complete"], 1)
        self.assertEqual(result["complete"], 0)
        self.assertEqual(result["sentence_recall"], 0)
        self.assertEqual(result["recall"], 1)

    def test_fts_omits_only_vector_identity(self):
        text = {"id": "a", "text": "graph", "source": {"revision": "r1"}}
        dense = {
            **text,
            "representation": {"dimension": 2},
            "embedding_processing": "unit",
        }
        hop.verify_projection(text, dense, dense=False)
        for candidate, mode in (
            (text, True),
            (dense, False),
            ({**text, "text": "edited"}, False),
        ):
            with self.assertRaises(ValueError):
                hop.verify_projection(candidate, dense, dense=mode)

    def test_projected_links_are_unique_literal_and_non_ambiguous(self):
        def row(key, title, text=""):
            return {
                "candidate": {
                    "id": key,
                    "source": {"section": title, "source_id": key},
                    "text": text,
                }
            }

        text = "Straße · ALPHA and Alpha, Test, 1864, ox, self, Alphabet"
        original = [
            row("a", "Self", text),
            row("b", "Alpha"),
            row("c", "Test"),
            row("d", "test"),
            row("e", "1864"),
            row("f", "ox"),
        ]
        linked = refs.project_links(original)
        self.assertNotIn("source_links", original[0]["candidate"])
        (target,) = linked[0]["candidate"]["source_links"]
        self.assertEqual(target["source_id"], "b")
        self.assertEqual(target["quote"], "ALPHA")
        self.assertEqual(target["start"], text.index("ALPHA"))

    def test_incomplete_pairs_and_wrong_links_are_rejected(self):
        with self.assertRaises(ValueError):
            refs.summary([], {"key": {}}, [])
        path = {
            "origin_id": "a",
            "origin_source": {"source_id": "a"},
            "link": {"source_id": "b", "document_id": "b", "revision": "v1"},
            "candidate_ids": ["b"],
            "status": "ok",
        }
        stage = {
            "status": "ok",
            "primary_count": 1,
            "linked_count": 1,
            "max_candidates": 16,
            "paths": [path],
        }
        by_id = {
            "a": {"source": path["origin_source"], "source_links": [path["link"]]},
            "b": {"source": {**path["link"], "revision": "v0"}},
        }
        with self.assertRaises(ValueError):
            refs.paths({"stages": {"reference_expansion": stage}}, by_id)

    def test_semantic_segments_are_a_complete_reconstructible_partition(self):
        text = "Água. " + "x" * 870 + "\n\n" + ("Linha de teste! " * 100)
        parts = list(semantic.sentences(text))
        self.assertEqual("".join(text[a:b] for a, b in parts), text)
        self.assertTrue(all(0 < b - a <= semantic.SIZE for a, b in parts))
        out = list(semantic.windows(len(text), {300: -0.8, 380: 0.1}))
        self.assertEqual(out[0], (0, 300, "adjacent_cosine"))
        self.assertEqual(out[-1][1], len(text))
        for (_, prev, _), (start, end, _) in itertools.pairwise(out):
            self.assertEqual(prev - start, semantic.OVERLAP)
            self.assertLessEqual(end - start, semantic.SIZE)

    def test_mmr_can_reduce_redundant_text(self):
        hits = [
            {"candidate": {"id": k}, "source_ranks": [{"raw_score": v}]}
            for k, v in zip(["a", "b", "c"], [1, 0.99, 0.92], strict=True)
        ]
        ranked = semantic.diversify(hits, {"a": [1, 0], "b": [1, 0], "c": [0, 1]}, k=2)
        self.assertEqual([x["candidate"]["id"] for x in ranked], ["a", "c"])
        self.assertEqual(len(hits), 3)

    def test_scoped_nli_replay_follows_supplied_channel_positions(self):
        sample = {
            "checks": [
                {
                    "candidate_id": "a",
                    "relation": "entailment",
                    "scores": {"a": 0.95, "b": 0.04, "c": 0.01},
                },
                {
                    "candidate_id": "b",
                    "relation": "contradiction",
                    "scores": {"a": 0.91, "b": 0.08, "c": 0.01},
                },
            ],
            "ranks": [
                [
                    {"channel": "lexical", "position": 1},
                    {"channel": "dense", "position": 1},
                ],
                [{"channel": "dense", "position": 2}],
            ],
        }
        self.assertEqual(
            scope.decision(sample, scope.ARMS["top4"])[0], "conflicting_evidence"
        )
        self.assertEqual(
            scope.decision(sample, scope.ARMS["dual_leader"]),
            ("documentary_support", ["a"], ["a"], []),
        )

    def test_batch_equality_includes_provenance(self):
        row = {
            "candidate": {"representation": {"dimension": 2}, "id": "a"},
            "vector": [0.9, 0.1],
        }
        out = {
            "items": [row],
            "representation": row["candidate"]["representation"],
            "execution": {"models_loaded": 1, "peak_tree_rss_kib": 1},
        }
        self.assertEqual(concurrent.verify_vectors(out, [row])["exact_vectors"], 1)
        for wrong in (
            [],
            [{**row, "vector": [0.8, 0.2]}],
            [{**row, "candidate": {**row["candidate"], "id": "b"}}],
        ):
            with self.assertRaises(ValueError):
                concurrent.verify_vectors(out, wrong)


class TransferControls(unittest.TestCase):
    def test_manually_frozen_truth_and_profiles(self):
        labels = rules.gold()
        counts = Counter()
        for q in transfers.questions():
            ids = rules.identifiers(q["query"])
            truth, _ = rules.expected(labels, ids)
            expected = rules.target_result(truth, ids)
            self.assertEqual(rules.combine(truth), expected)
            self.assertEqual(ids, rules.identifiers(transfers.visual_prompt(q)))
            counts[expected["status"]] += 1
        self.assertEqual(counts, {"ready": 24, "conflict": 14, "incomplete": 14})

    def test_exact_keys_conflicts_and_missing_policy(self):
        def field(kind, text, **metadata):
            return {"text": text, "metadata": {"kind": kind, **metadata}}

        row = {
            "ticket": "EX-9999",
            "pieces": "2",
            "date": "2026-03-04",
            "class": "Glass",
            "zone": "West",
            "route": "Paris",
        }
        entries = [
            field("manifest", json.dumps(row), ticket="EX-9999"),
            field(
                "rate",
                "Period 2026-03. Class Glass. Unit price 300 cents.",
                **{"class": "Glass", "month": "2026-03"},
            ),
            field(
                "rate",
                "Period 2026-01. Class Glass. Unit price 500 cents.",
                **{"class": "Glass", "month": "2026-01"},
            ),
            field(
                "fee",
                "Handling period 2026-03. Add 10 cents per transfer.",
                month="2026-03",
            ),
            field("surcharge", "West surcharge 8 cents"),
            field("credit", "West credit 3 cents"),
            field("radio", "For Paris, use the blue gate.", city="paris"),
            field("sign", "Paris\nGate Blue", city="paris"),
        ]
        self.assertEqual(
            rules.conclude(entries, "EX-9999"),
            {"status": "ready", "cents": 615, "gate": "blue"},
        )
        self.assertEqual(rules.conclude(entries, "EX-999")["status"], "incomplete")
        self.assertEqual(
            rules.conclude(entries[:-1], "EX-9999")["status"], "incomplete"
        )
        self.assertEqual(
            rules.conclude(entries[:5] + entries[6:], "EX-9999")["status"], "incomplete"
        )
        entries.append(field("sign", "Paris Gate Red", city="paris"))
        decision = rules.conclude(entries, "EX-9999")
        self.assertEqual(rules.combine({"EX-9999": decision}), {"status": "conflict"})

    def test_unknown_city_never_repaired_with_the_expected_city(self):
        self.assertEqual(
            transfers.route("Form a grid, use the black gate.", "radio"), (None, None)
        )
        row = {"city": "Rome", "gate": "green", "language": "en", "truth": "Rome green"}
        result = speech_terms.score(row, "London green")
        self.assertEqual(result["invented_in_list"], 1)
        self.assertEqual(result["city"], 0)
        self.assertEqual(result["gate"], 1)

    def test_duplicate_ocr_identifiers_and_nonmatches_are_not_guessed(self):
        record = {"text": "Lote 12: 80 kg\nLote 12: 99 kg\nLote 123: 12 kg"}
        self.assertIsNone(quantities.locate(record, "12"))
        self.assertIsNone(quantities.locate(record, "1"))
        label = quantities.locate(record, "123")
        self.assertEqual(
            record["text"][label["start"] : label["end"]], "Lote 123: 12 kg"
        )
        stats = Counter(c["target"] for c in quantities.cases())
        self.assertEqual(stats, {"equal": 32, "different": 16, "unresolved": 16})
