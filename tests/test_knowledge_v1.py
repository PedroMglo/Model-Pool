import unittest
from itertools import pairwise
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp.chunking import chunk
from model_pool_mcp.errors import PoolError
from model_pool_mcp.knowledge import ProviderRegistry, compose, encode_chunks
from model_pool_mcp.knowledge_contracts import (
    Candidate,
    ChunkRequest,
    EncodeChunksRequest,
    KnowledgeRequest,
    ProviderDescription,
    Ranking,
    Representation,
)

REP = Representation(representation_id="example:v1", revision="r1", dimension=3)


def candidate(key, source="guide", text="The pool opens at eight.", **fields):
    return {
        "id": key,
        "text": text,
        "source": {"source_id": source, "page": 2},
        **fields,
    }


class KnowledgeContracts(unittest.TestCase):
    def test_chunks_preserve_timed_derivative_and_model_annotations(self):
        segment = {
            "id": "transcript-4",
            "text": "O equipamento é controlado pela válvula vermelha. " * 4,
            "source": {
                "source_id": "recording",
                "modality": "video",
                "timestamp_start": 3.2,
                "timestamp_end": 8.5,
            },
            "derivation": "transcript",
            "model": "asr",
            "model_revision": "r1",
            "related_ids": ["frame-6"],
            "quality": {"language": "pt"},
        }
        result = chunk(ChunkRequest(segments=[segment], size=90, overlap=20))
        self.assertGreater(len(result["chunks"]), 1)
        for item in result["chunks"]:
            self.assertEqual(item["source"]["timestamp_start"], 3.2)
            self.assertEqual(item["source"]["timestamp_end"], 8.5)
            for key in (
                "derivation",
                "model",
                "model_revision",
                "related_ids",
                "quality",
            ):
                self.assertEqual(item[key], segment[key])
            self.assertEqual(item["text"], segment["text"][item["start"] : item["end"]])
        segment.pop("derivation")
        with self.assertRaises(ValidationError):
            ChunkRequest(segments=[segment])

    def test_fixed_and_recursive_preserve_offsets_and_regions(self):
        value = "Parágrafo com informação. " * 15 + "\n\nSecond section. " * 5
        for strategy in ("fixed", "recursive"):
            with self.subTest(strategy=strategy):
                result = chunk(
                    ChunkRequest(
                        strategy=strategy,
                        size=100,
                        overlap=20,
                        segments=[
                            {
                                "id": "p1",
                                "offset": 32,
                                "text": value,
                                "source": {"page": 3},
                            },
                            {"id": "p2", "text": "Duas colunas", "source": {"page": 4}},
                            {"id": "blank", "text": "  "},
                        ],
                    )
                )
                rows = result["chunks"]
                first = [row for row in rows if row["source"]["page"] == 3]
                self.assertEqual(first[0]["start"], 32)
                self.assertEqual(first[-1]["end"], 32 + len(value))
                for row in first:
                    self.assertEqual(
                        row["text"], value[row["start"] - 32 : row["end"] - 32]
                    )
                for prev, following in pairwise(first):
                    self.assertEqual(prev["end"] - 20, following["start"])
                self.assertEqual(rows[-1]["text"], "Duas colunas")
                self.assertEqual(result["empty_segments"], ["blank"])

    def test_dense_rejects_mismatched_candidates(self):
        with self.assertRaises(ValidationError):
            Ranking(
                id="dense",
                channel="dense",
                representation=REP,
                hits=[{"candidate": candidate("a")}],
            )

    def test_conflicting_candidate_ids_rejected(self):
        out = KnowledgeRequest(
            query="When?",
            rankings=[
                {
                    "id": "a",
                    "channel": "provided",
                    "hits": [{"candidate": candidate("hit")}],
                },
                {
                    "id": "b",
                    "channel": "provided",
                    "hits": [{"candidate": candidate("hit", "other")}],
                },
            ],
        )
        with self.assertRaisesRegex(PoolError, "conflicting records"):
            compose(out, ProviderRegistry())

    def test_hybrid_fuses_by_id_and_preserves_filters_and_provenance(self):
        request = KnowledgeRequest(
            query="When?",
            filters={"source_id": "guide"},
            rankings=[
                {
                    "id": "fts",
                    "channel": "lexical",
                    "hits": [
                        {"candidate": candidate("x", "discard")},
                        {"candidate": candidate("a")},
                        {"candidate": candidate("b")},
                    ],
                },
                {
                    "id": "e5",
                    "channel": "dense",
                    "representation": REP,
                    "hits": [
                        {"candidate": candidate("b", representation=REP)},
                        {"candidate": candidate("c", representation=REP)},
                    ],
                },
            ],
        )
        out = compose(request, ProviderRegistry())
        self.assertEqual(out["method"], "rrf")
        self.assertEqual(out["hits"][0]["candidate"]["id"], "b")
        self.assertEqual(out["hits"][0]["candidate"]["source"]["page"], 2)
        self.assertEqual(
            out["hits"][0]["candidate"]["representation"], REP.model_dump()
        )
        self.assertEqual(
            [x["position"] for x in out["hits"][0]["source_ranks"]], [3, 1]
        )
        self.assertEqual(out["exact_duplicates"], {"a": "b", "c": "b"})

    def test_provider_is_explicit_and_scope_is_rechecked(self):
        class Provider:
            def describe(self):
                return ProviderDescription(id="fixture", strategies=["lexical"])

            def search(self, request):
                return [
                    Ranking(
                        id="lexical",
                        channel="lexical",
                        hits=[{"candidate": candidate("outside", "other")}],
                    )
                ]

        request = KnowledgeRequest(
            query="When?",
            provider_id="fixture",
            search={
                "query": "When?",
                "strategy": "lexical",
                "filters": {"source_id": "guide"},
            },
        )
        with self.assertRaisesRegex(PoolError, "disabled"):
            compose(request, ProviderRegistry())
        with self.assertRaisesRegex(PoolError, "out-of-scope"):
            compose(request, ProviderRegistry([Provider()]))

    def test_encode_keeps_batch_and_aborts_on_representation_mismatch(self):
        rows = [Candidate(**candidate(str(i))) for i in range(17)]
        result = {
            "status": "ok",
            "result": {
                "dimension": 3,
                "vectors": [[1.0, 0, 0]] * 17,
                "representation_id": REP.representation_id,
                "processing": "e5_passage_prefix",
                "role": "passage",
            },
            "operations": [{"provenance": {"revision": REP.revision}}],
            "execution": {},
        }
        with patch("model_pool_mcp.knowledge.execute", return_value=result) as worker:
            out = encode_chunks(
                EncodeChunksRequest(chunks=rows, expected_representation=REP)
            )
            groups = worker.call_args.args[0].inputs.embedding_batches
            self.assertEqual(list(map(len, groups)), [16, 1])
            self.assertEqual(
                worker.call_args.args[0].inputs.expected_embedding_representation,
                REP.representation_id,
            )
            self.assertEqual(out["items"][-1]["candidate"]["id"], "16")
            result["result"]["processing"] = "paraphrase_symmetric"
            alternate = encode_chunks(EncodeChunksRequest(chunks=rows))
            self.assertEqual(
                alternate["items"][0]["candidate"]["embedding_processing"],
                "paraphrase_symmetric",
            )
            previous = [item["candidate"] for item in out["items"]]
            with self.assertRaisesRegex(PoolError, "Different passage processing"):
                encode_chunks(EncodeChunksRequest(chunks=previous))
            result["result"]["processing"] = "e5_passage_prefix"
            with self.assertRaisesRegex(PoolError, "index space"):
                encode_chunks(
                    EncodeChunksRequest(
                        chunks=rows,
                        expected_representation=REP.model_copy(
                            update={"revision": "r2"}
                        ),
                    )
                )

    def test_claim_outcomes_and_model_failure_keep_evidence(self):
        request = KnowledgeRequest(
            query="When?",
            claims=[{"id": "opening", "text": "At eight."}],
            rankings=[
                {
                    "id": "input",
                    "channel": "provided",
                    "hits": [
                        {"candidate": candidate("a")},
                        {"candidate": candidate("b")},
                    ],
                }
            ],
        )
        relations = [
            {
                "relation": "entailment",
                "scores": {"entailment": 0.9, "contradiction": 0.04, "neutral": 0.06},
            },
            {
                "relation": "contradiction",
                "scores": {"entailment": 0.02, "contradiction": 0.95, "neutral": 0.03},
            },
        ]
        operation = {
            "provenance": {"model": "fixture"},
            "elapsed_ms": 1,
            "peak_tree_rss_kib": 1,
        }
        with patch(
            "model_pool_mcp.knowledge.execute",
            return_value={
                "status": "ok",
                "result": {"relations": relations},
                "operations": [operation],
            },
        ):
            out = compose(request, ProviderRegistry())
        self.assertTrue(out["abstained"])
        self.assertEqual(out["claims"][0]["status"], "conflicting_evidence")
        self.assertEqual(out["claims"][0]["support"], ["a"])
        self.assertEqual(out["claims"][0]["contradiction"], ["b"])
        with patch(
            "model_pool_mcp.knowledge.execute",
            return_value={
                "status": "error",
                "errors": [{"code": "token_limit"}],
            },
        ):
            out = compose(request, ProviderRegistry())
        self.assertEqual(out["status"], "partial")
        self.assertEqual(len(out["hits"]), 2)
        self.assertEqual(out["claims"][0]["status"], "insufficient_evidence")

    def test_completed_empty_entity_search_keeps_retrieval_available(self):
        requests = KnowledgeRequest(
            rankings=[
                {
                    "id": "input",
                    "channel": "provided",
                    "hits": [{"candidate": candidate("a")}],
                }
            ],
            entity_labels=["person", "city"],
        )
        receipt = {
            "capability": "extract_entities",
            "model": "gliner-multi",
            "revision": "r1",
            "elapsed_ms": 10,
            "peak_tree_rss_kib": 1024,
        }
        for matches in ([receipt], []):
            with self.subTest(matches=bool(matches)), patch(
                "model_pool_mcp.knowledge.execute",
                return_value={
                    "status": "abstain",
                    "error": {"code": "empty_result"},
                    "execution": {"no_matches": matches},
                },
            ):
                out = compose(requests, ProviderRegistry())
            stage = out["stages"]["entities"]
            if matches:
                self.assertEqual(out["status"], "ok")
                self.assertFalse(out["abstained"])
                self.assertEqual(stage["reviewed"], 1)
                self.assertEqual(stage["mentions"], 0)
                self.assertEqual(stage["provenance"]["revision"], "r1")
                self.assertEqual(out["hits"][0]["entities"], [])
            else:
                self.assertEqual(out["status"], "partial")
                self.assertTrue(out["abstained"])
                self.assertEqual(stage["code"], "empty_result")
                self.assertNotIn("entities", out["hits"][0])
