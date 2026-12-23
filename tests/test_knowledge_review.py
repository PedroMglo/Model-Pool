"""Cross-modal retrieval routes and evidence checks without private inputs."""

import base64
import io
import os
import sys
import threading
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp.errors import PoolError
from model_pool_mcp.knowledge import ProviderRegistry, compose, encode_chunks
from model_pool_mcp.knowledge_contracts import (
    EncodeChunksRequest,
    KnowledgeRequest,
    ProviderDescription,
    Ranking,
    VectorCollection,
)
from model_pool_mcp.providers.postgres import PostgresConfig

REP = {"representation_id": "shared-visual:1", "revision": "r3", "dimension": 3}
TEXT = {"modality": "text", "processing": "tokens_v1"}
IMAGE = {"modality": "image", "processing": "crop_v1"}
PROFILE = {"queries": [TEXT, IMAGE], "indexed": [IMAGE]}
QUERY = {"representation": REP, "values": [1, 0, 0], **TEXT}


def vector_item(key, values, page=1):
    return {
        "vector": values,
        "candidate": {
            "id": key,
            "source": {"source_id": key, "page": page, "modality": "image"},
            "derivation": "direct_observation",
            "representation": REP,
            "embedding_processing": "crop_v1",
        },
    }


def collection():
    return {
        "id": "visual",
        "query": QUERY,
        "vector_profile": PROFILE,
        "items": [
            vector_item("b", [1, 1, 1]),
            vector_item("a", [0.01, 0, 0]),
            vector_item("c", [-1, 0, 0], 2),
        ],
    }


def excerpt(key, **overrides):
    text = "A rua abre às oito."
    return {
        "id": key,
        "source": {
            "source_id": "film",
            "modality": "video",
            "revision": "r1",
            "segment_id": key,
            "parent_id": "p1",
            "timestamp_start": 1.25,
        },
        "text": text,
        "start": 30,
        "end": 30 + len(text),
        "derivation": "transcript",
        **overrides,
    }


def supplied(*items, **kwargs):
    return KnowledgeRequest(
        rankings=[
            {
                "id": "consumer",
                "channel": "provided",
                "hits": [{"candidate": item} for item in items],
            }
        ],
        **kwargs,
    )


class TemporalEvidenceTests(unittest.TestCase):
    def test_alignment_is_half_open_versioned_and_bounded_by_shortlist(self):
        film = {"source_id": "movie", "modality": "video", "revision": "release-1"}
        audio = {**film, "modality": "audio"}
        rows = [
            excerpt(
                "before", source={**audio, "timestamp_start": 0, "timestamp_end": 1.25}
            ),
            excerpt(
                "after", source={**audio, "timestamp_start": 1.25, "timestamp_end": 3}
            ),
            excerpt(
                "frame", source={**film, "timestamp_start": 1.25}, derivation="ocr"
            ),
            excerpt("cue", source={**film, "timestamp_start": 1.25}),
            excerpt("scene", source={**film, "timestamp_start": 2, "timestamp_end": 4}),
            excerpt(
                "revision", source={**film, "revision": "other", "timestamp_start": 2}
            ),
            excerpt(
                "document",
                source={**film, "document_id": "other", "timestamp_start": 2},
            ),
            excerpt(
                "unversioned", source={**film, "revision": None, "timestamp_start": 2}
            ),
            excerpt("unlocated", source=film),
            excerpt("not-selected", source={**film, "timestamp_start": 2}),
        ]
        with patch("model_pool_mcp.knowledge.execute") as worker:
            result = compose(
                supplied(*rows, temporal_alignment=True, limit=9), ProviderRegistry()
            )
            self.assertFalse(result["abstained"])
            stage = result["stages"]["temporal_alignment"]
            links = {tuple(r["candidate_ids"]): r for r in stage["links"]}
            self.assertEqual(
                set(links),
                {
                    ("after", "frame"),
                    ("after", "cue"),
                    ("after", "scene"),
                    ("frame", "cue"),
                },
            )
            self.assertEqual(links["frame", "cue"]["relation"], "coincident")
            self.assertEqual(links["after", "frame"]["relation"], "point_in_interval")
            self.assertEqual(links["after", "scene"]["timestamp_start"], 2)
            self.assertEqual(links["after", "scene"]["timestamp_end"], 3)
            self.assertEqual(
                [x["reason"] for x in stage["excluded"]],
                ["unversioned_source", "missing_time"],
            )
            missing = compose(
                supplied(*rows[:2], temporal_alignment=True), ProviderRegistry()
            )
            self.assertEqual(
                missing["stages"]["temporal_alignment"]["status"],
                "insufficient_evidence",
            )
            self.assertTrue(missing["abstained"])
            default = compose(supplied(*rows[:2]), ProviderRegistry())
            self.assertFalse(default["abstained"])
            self.assertNotIn("temporal_alignment", default["stages"])
            worker.assert_not_called()

    def test_encoding_does_not_replace_a_different_processing_method(self):
        chunk = excerpt(
            "from-query", representation=REP, embedding_processing="e5_query_prefix"
        )
        with patch("model_pool_mcp.knowledge.execute") as worker:
            with self.assertRaises(PoolError) as raised:
                encode_chunks(EncodeChunksRequest(chunks=[chunk]))
            self.assertEqual(raised.exception.code, "representation_mismatch")
            worker.assert_not_called()
        for field in ("representation_id", "revision"):
            chunk["representation"] = {**REP, field: " "}
            with self.assertRaises(ValidationError):
                EncodeChunksRequest(chunks=[chunk])


def success(**result):
    return {
        "status": "ok",
        "result": result,
        "operations": [
            {
                "provenance": {"model": "fixture", "revision": "1"},
                "elapsed_ms": 1,
                "peak_tree_rss_kib": 2,
            }
        ],
    }


class VectorRoutes(unittest.TestCase):
    def test_collection_cosine_filters_and_no_vector_disclosure(self):
        result = compose(
            KnowledgeRequest(collections=[collection()], filters={"page": 1}),
            ProviderRegistry(),
        )
        self.assertEqual([r["candidate"]["id"] for r in result["hits"]], ["a", "b"])
        self.assertAlmostEqual(result["hits"][0]["source_ranks"][0]["raw_score"], 1)
        self.assertAlmostEqual(
            result["hits"][1]["source_ranks"][0]["raw_score"], 3**-0.5
        )
        self.assertNotIn(
            "values", result["stages"]["retrieval"]["cosine_collections"][0]["query"]
        )
        self.assertNotIn("vector", result["hits"][0]["candidate"])
        self.assertTrue(
            compose(
                KnowledgeRequest(collections=[collection()], filters={"page": 3}),
                ProviderRegistry(),
            )["abstained"]
        )

    def test_collection_rejects_mismatches_and_duplicates(self):
        for field, value in (
            ("revision", "other"),
            ("representation_id", "other"),
            ("dimension", 2),
        ):
            data = collection()
            data["items"][0]["candidate"]["representation"] = {**REP, field: value}
            with self.assertRaises(ValidationError):
                VectorCollection(**data)
        for vector in ([0, 0, 0], [1, 1], [1, 1, float("nan")], [0, 0, 1e15]):
            data = collection()
            data["items"][0]["vector"] = vector
            with self.assertRaises(ValidationError):
                VectorCollection(**data)
        data = collection()
        data["items"][0]["candidate"]["embedding_processing"] = "another_crop"
        with self.assertRaises(ValidationError):
            VectorCollection(**data)
        with self.assertRaises(ValidationError):
            KnowledgeRequest(collections=[collection(), collection()])
        with self.assertRaises(ValidationError):
            KnowledgeRequest(
                collections=[collection()],
                provider_id="db",
                search={"strategy": "dense", "vector": QUERY},
            )
        with self.assertRaises(ValidationError):
            VectorCollection(
                **{**collection(), "query": {**QUERY, "modality": "video"}}
            )

    def test_collection_value_budget(self):
        rep = {**REP, "dimension": 4096}
        items = [vector_item(str(i), [1] * 4096) for i in range(17)]
        for row in items:
            row["candidate"]["representation"] = rep
        with self.assertRaisesRegex(ValidationError, "value budget"):
            KnowledgeRequest(
                collections=[
                    {
                        **collection(),
                        "query": {**QUERY, "representation": rep, "values": [1] * 4096},
                        "items": items,
                    }
                ]
            )

    def test_registry_checks_query_before_call_and_index_after_call(self):
        class Provider:
            calls = 0

            def describe(self):
                return ProviderDescription(
                    id="shared",
                    strategies=["dense"],
                    representation=REP,
                    vector_profile=PROFILE,
                )

            def search(self, request):
                self.calls += 1
                item = vector_item("bad", [1, 0, 0])["candidate"]
                item["embedding_processing"] = "wrong"
                return [
                    Ranking(
                        id="dense",
                        channel="dense",
                        representation=REP,
                        hits=[{"candidate": item}],
                    )
                ]

        provider = Provider()
        registry = ProviderRegistry([provider])
        self.assertEqual(registry.discover()[0]["vector_profile"], PROFILE)

        def request(query):
            return KnowledgeRequest(
                provider_id="shared", search={"strategy": "dense", "vector": query}
            )

        with self.assertRaises(PoolError) as error:
            compose(request({**QUERY, "processing": "other"}), registry)
        self.assertEqual(error.exception.code, "representation_mismatch")
        self.assertEqual(provider.calls, 0)
        with self.assertRaises(PoolError) as error:
            compose(request(QUERY), registry)
        self.assertEqual(error.exception.code, "invalid_output")
        self.assertEqual(provider.calls, 1)
        with self.assertRaises(ValidationError):
            PostgresConfig(
                id="wrong",
                schema_name="x",
                relation="y",
                dsn="local",
                representation=REP,
                vector_profile=PROFILE,
            )

    def test_parent_priority_is_scoped_and_preserves_input_order(self):
        a, b, c, d, e = [excerpt(k) for k in "abcde"]
        a["source"]["section"] = "Agenda"
        selected = compose(
            supplied(a, b, filters={"section": "Agenda"}), ProviderRegistry()
        )
        self.assertEqual(selected["retrieval_order"], ["a"])
        c["source"]["revision"] = "r2"
        d["source"]["parent_id"] = "p2"
        e["source"]["source_id"] = "another"
        out = compose(
            supplied(a, b, c, d, e, selection="distinct_parents", limit=4),
            ProviderRegistry(),
        )
        self.assertEqual(out["retrieval_order"], list("abcde"))
        self.assertEqual([h["candidate"]["id"] for h in out["hits"]], list("acde"))
        self.assertEqual(out["stages"]["selection"]["parents_in_pool"], 4)
        match = compose(
            supplied(
                a,
                b,
                c,
                d,
                e,
                filters={
                    "parent_id": "p1",
                    "segment_id": "b",
                    "revision": "r1",
                    "derivation": "transcript",
                },
            ),
            ProviderRegistry(),
        )
        self.assertEqual(match["retrieval_order"], ["b"])

    def test_policy_and_cancellation_before_lookup(self):
        with patch.dict(os.environ, MODEL_POOL_MIN_RISK="critical"):
            with self.assertRaises(PoolError) as err:
                compose(supplied(excerpt("a")), ProviderRegistry())
            self.assertEqual(err.exception.code, "independent_verification_unavailable")
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaises(PoolError) as err:
            compose(supplied(excerpt("a")), ProviderRegistry(), cancelled=cancelled)
        self.assertEqual(err.exception.code, "cancelled")


class SourceChecks(unittest.TestCase):
    def test_citation_checks_are_per_claim_and_keep_negation_context(self):
        cite = {"candidate_id": "a", "start": 2, "quote": "rua", "revision": "r1"}
        claims = [
            {"id": str(i), "text": "A rua abre.", "citations": [citation]}
            for i, citation in enumerate(
                [
                    cite,
                    {**cite, "start": 3},
                    {**cite, "revision": "r2"},
                    {**cite, "candidate_id": "gone"},
                ]
            )
        ]
        with patch(
            "model_pool_mcp.knowledge.execute",
            return_value=success(
                relations=[
                    {
                        "relation": "entailment",
                        "scores": {
                            "entailment": 0.95,
                            "contradiction": 0.03,
                            "neutral": 0.02,
                        },
                    }
                ]
            ),
        ) as worker:
            out = compose(
                supplied(excerpt("a"), excerpt("b"), claims=claims), ProviderRegistry()
            )
        self.assertEqual(len(worker.call_args.args[0].inputs.claim_pairs), 1)
        self.assertEqual(
            worker.call_args.args[0].inputs.claim_pairs[0].evidence,
            excerpt("a")["text"],
        )
        self.assertEqual(
            [row["citations"][0]["status"] for row in out["claims"]],
            ["matched", "quote_mismatch", "revision_mismatch", "outside_shortlist"],
        )
        self.assertEqual(out["claims"][0]["citations"][0]["source_start"], 32)
        self.assertEqual(out["coverage"]["supported_claims"], 1)
        self.assertTrue(out["abstained"])

    def test_no_nli_for_visual_or_incomplete_sources(self):
        items = [
            excerpt("a", derivation="native_text"),
            excerpt("b", derivation="detection"),
            excerpt("c", quality={"truncated": "TRUE"}),
            excerpt("d", derivation="model_inference"),
            excerpt("e", source={"modality": "image"}, derivation="transcript"),
            excerpt("f", source={"modality": "audio"}, derivation="ocr"),
            excerpt("g", source={"modality": "text"}, derivation="translated_text"),
        ]
        with patch("model_pool_mcp.knowledge.execute") as worker:
            out = compose(
                supplied(
                    *items,
                    claims=[{"id": "c", "text": "Abre."}],
                    entity_labels=["location"],
                ),
                ProviderRegistry(),
            )
        worker.assert_not_called()
        self.assertEqual(out["stages"]["nli"]["code"], "no_textual_evidence")
        self.assertTrue(out["abstained"])

    def test_incomplete_pairs_never_release_definitive_checks(self):
        with patch(
            "model_pool_mcp.knowledge.execute",
            return_value=success(
                relations=[
                    {
                        "relation": "entailment",
                        "scores": {
                            "entailment": 0.95,
                            "contradiction": 0.03,
                            "neutral": 0.02,
                        },
                    }
                ]
            ),
        ):
            out = compose(
                supplied(
                    excerpt("a"), excerpt("b"), claims=[{"id": "c", "text": "Abre."}]
                ),
                ProviderRegistry(),
            )
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["stages"]["nli"]["code"], "invalid_output")
        self.assertEqual(out["claims"][0]["checks"], [])
        self.assertTrue(out["abstained"])

    def test_entity_spans_and_source_requirements(self):
        found = {
            "text_index": 0,
            "start": 2,
            "end": 5,
            "text": "rua",
            "label": "location",
            "score": 0.83,
        }
        req = supplied(
            excerpt("a"),
            excerpt("b"),
            excerpt("frame", derivation="detection"),
            entity_labels=["location"],
            requirements=[
                {
                    "id": "two",
                    "filters": {"derivation": "transcript"},
                    "minimum_sources": 2,
                },
                {"id": "visual", "filters": {"derivation": "detection"}},
            ],
        )
        with patch(
            "model_pool_mcp.knowledge.execute",
            return_value=success(text_count=2, entities=[found]),
        ) as worker:
            out = compose(req, ProviderRegistry())
        self.assertEqual(len(worker.call_args.args[0].inputs.texts), 2)
        self.assertEqual(out["hits"][0]["entities"][0]["source_end"], 35)
        self.assertEqual(out["hits"][1]["entities"], [])
        self.assertNotIn("entities", out["hits"][2])
        self.assertEqual(
            [x["met"] for x in out["coverage"]["requirements"]], [False, True]
        )
        self.assertTrue(out["abstained"])
        with patch(
            "model_pool_mcp.knowledge.execute",
            return_value=success(text_count=2, entities=[{**found, "text": "Rua"}]),
        ):
            failure = compose(req, ProviderRegistry())
        self.assertEqual(failure["stages"]["entities"]["code"], "invalid_output")
        self.assertFalse(any("entities" in hit for hit in failure["hits"]))

    def test_one_step_budget_across_specialists(self):
        req = supplied(
            excerpt("a"),
            entity_labels=["location"],
            claims=[{"id": "one", "text": "Opens"}],
        )
        with (
            patch.dict(os.environ, MODEL_POOL_MAX_STEPS="1"),
            patch(
                "model_pool_mcp.knowledge.execute",
                return_value=success(text_count=1, entities=[]),
            ) as worker,
        ):
            out = compose(req, ProviderRegistry())
        self.assertEqual(worker.call_count, 1)
        self.assertEqual(out["stages"]["nli"]["code"], "step_budget")
        self.assertTrue(out["abstained"])


@unittest.skipUnless(
    os.getenv("MODEL_POOL_TEST_LIVE_MODELS") == "1", "Needs installed specialists"
)
class StdioEvidence(unittest.IsolatedAsyncioTestCase):
    async def test_real_granted_csv_and_cooperative_retrieval(self):
        from pathlib import Path

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        from examples.knowledge_csv import POLICY, call, search

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env={
                k: os.environ[k]
                for k in (
                    "PATH",
                    "HOME",
                    "PYTHONPATH",
                    "MODEL_POOL_HOME",
                    "MODEL_POOL_CONSUMER",
                    "XDG_RUNTIME_DIR",
                )
                if k in os.environ
            },
        )
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            table = (
                Path(__file__).resolve().parents[1] / "examples/knowledge-sample.csv"
            )
            out = await search(
                session,
                table,
                "Como posso consultar os negativos fotográficos de vidro?",
                ["item", "description", "room"],
                revision="demo-v1",
            )
            self.assertEqual(
                (out["records"], out["read_requests"], out["chunks"]), (5, 3, 5)
            )
            first = out["hits"][0]
            self.assertEqual(first["source"]["locator"], "record=1")
            self.assertEqual(first["source"]["provenance"]["physical_lines"], "2-3")
            self.assertNotIn("text", first)
            # The cooperative encoder returns similarities rather than a vector batch.
            result = await call(
                session,
                "analyze",
                capabilities=["rerank"],
                language="en",
                policy=POLICY,
                inputs={
                    "query": "ferry",
                    "passages": ["Ferry schedule", "Boat crossing times", "Meeting"],
                    "retrieval_mode": "cooperative",
                },
            )
            self.assertEqual(
                [op["capability"] for op in result["operations"]], ["embed", "rerank"]
            )
            self.assertEqual(len(result["result"]["ranking"]), 3)

    async def test_real_ocr_entities_and_nli_with_exact_offsets(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (1350, 150), "white")
        ImageDraw.Draw(image).text(
            (25, 35),
            "Maria Silva works in Lisbon.",
            fill="black",
            font=ImageFont.load_default(size=76),
        )
        png = io.BytesIO()
        image.save(png, format="PNG")
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env={
                k: os.environ[k]
                for k in ("PATH", "HOME", "PYTHONPATH", "MODEL_POOL_HOME")
                if k in os.environ
            },
        )
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            response = await session.call_tool(
                "observe_media_v1",
                {
                    "request": {
                        "analysis": {
                            "capabilities": ["ocr"],
                            "language": "en",
                            "inputs": {
                                "file_type": "png",
                                "file_b64": base64.b64encode(png.getvalue()).decode(),
                            },
                        },
                        "source": {
                            "source_id": "poster",
                            "modality": "image",
                            "revision": "1",
                        },
                    }
                },
            )
            self.assertFalse(response.isError, response)
            poster = response.structuredContent["items"][0]["candidate"]
            self.assertIn("Maria Silva", poster["text"])
            request = supplied(
                poster,
                entity_labels=["person", "city"],
                claims=[
                    {
                        "id": "claim",
                        "text": "Maria Silva works in Lisbon.",
                        "citations": [
                            {
                                "candidate_id": poster["id"],
                                "start": 0,
                                "quote": "Maria Silva",
                                "revision": "1",
                            }
                        ],
                    }
                ],
                requirements=[{"id": "printed", "filters": {"derivation": "ocr"}}],
            )
            checked = await session.call_tool(
                "knowledge_v1",
                {"request": request.model_dump(mode="json", exclude_defaults=True)},
            )
            self.assertFalse(checked.isError, checked)
            result = checked.structuredContent
            self.assertEqual(result["status"], "ok", result["stages"])
            self.assertTrue(result["coverage"]["requirements"][0]["met"])
            spans = result["hits"][0]["entities"]
            self.assertIn("Maria Silva", {s["text"] for s in spans})
            for span in spans:
                self.assertEqual(
                    span["text"], poster["text"][span["start"] : span["end"]]
                )
            self.assertEqual(result["claims"][0]["checks"][0]["basis"], "ocr")
            self.assertEqual(result["claims"][0]["citations"][0]["status"], "matched")
