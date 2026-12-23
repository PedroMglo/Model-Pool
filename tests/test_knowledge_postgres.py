"""Live tests against the explicitly configured disposable SQL fixture."""

import os
import unittest

from model_pool_mcp.errors import PoolError
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import KnowledgeRequest, Representation
from model_pool_mcp.providers.postgres import (
    PostgresConfig,
    PostgresProvider,
    _web_terms,
)

REP = Representation(representation_id="synthetic:v1", revision="r1", dimension=3)
QUERY = "library Saturdays"


class PostgreSQLTerms(unittest.TestCase):
    def test_numeric_phrases_and_legacy_terms(self):
        phrase = 'Ação EX-015 AÇÃO — Rua-do-Sol, "EX-015".'
        self.assertEqual(
            _web_terms(phrase), '"ação" OR "ex" OR "015" OR "rua" OR "do" OR "sol"'
        )
        self.assertEqual(
            _web_terms(phrase, keep_compounds=True),
            '"ação" OR "ex-015" OR "rua" OR "do" OR "sol"',
        )
        self.assertEqual(
            _web_terms("A/10 12.50 ref_2 2026-02-19", keep_compounds=True),
            '"a/10" OR "12.50" OR "ref_2" OR "2026-02-19"',
        )
        self.assertEqual(
            _web_terms('"-(EX-15)| !Test:*', keep_compounds=True), '"ex-15" OR "test"'
        )
        self.assertEqual(_web_terms('"" | -*', keep_compounds=True), "")


@unittest.skipUnless(
    os.getenv("MODEL_POOL_TEST_PG_DSN"), "Requires disposable pgvector fixture"
)
class LivePostgres(unittest.TestCase):
    def setUp(self):
        self.config = PostgresConfig(
            id="fixture",
            dsn=os.environ["MODEL_POOL_TEST_PG_DSN"],
            schema_name="fixture_knowledge",
            relation="passages",
            representation=REP,
        )
        self.registry = ProviderRegistry([PostgresProvider(self.config)])

    def test_numeric_compounds_survive_simple_fts_before_top_one(self):
        def find(q, mode="compound_terms"):
            provider = PostgresProvider(
                self.config.model_copy(
                    update={"relation": "codes", "lexical_query_mode": mode}
                )
            )
            response = compose(
                KnowledgeRequest(
                    query=q,
                    provider_id="fixture",
                    limit=1,
                    search={"query": q, "strategy": "lexical", "pool_size": 1},
                ),
                ProviderRegistry([provider]),
            )
            return [r["candidate"]["id"] for r in response["hits"]]

        self.assertEqual(find("Onde consta EX-6105?", "any_terms"), ["first"])
        self.assertEqual(find("Onde consta EX-6105?"), ["target"])
        self.assertEqual(find("What was EX-61050?"), ["first"])
        self.assertEqual(find("EX-610"), [])
        self.assertEqual(find("Em 2026-03-19"), ["date"])
        self.assertEqual(find("Is it 12.50?"), ["price"])
        self.assertEqual(find("AA/778"), ["path"])

    def retrieve(
        self, strategy, *, vector=REP, source_filter=None, rerank=False, claims=()
    ):
        search = {
            "strategy": strategy,
            "query": QUERY,
            "filters": source_filter or {},
        }
        if strategy != "lexical":
            search["vector"] = {"representation": vector, "values": [1, 0, 0]}
        return compose(
            KnowledgeRequest(
                query=QUERY,
                provider_id="fixture",
                search=search,
                rerank=rerank,
                claims=list(claims),
            ),
            self.registry,
        )

    def test_lexical_and_dense(self):
        out = self.retrieve(
            "lexical", source_filter={"metadata": {"language": "en", "region": "north"}}
        )
        self.assertEqual(
            {hit["candidate"]["id"] for hit in out["hits"]}, {"en-open", "en-conflict"}
        )
        out = self.retrieve("dense")
        self.assertEqual(
            [hit["candidate"]["id"] for hit in out["hits"]],
            ["pt-open", "en-open", "en-conflict", "pt-irrelevant"],
        )
        self.assertEqual(out["hits"][0]["candidate"]["source"]["page"], 2)
        self.assertEqual(
            out["hits"][0]["candidate"]["representation"], REP.model_dump()
        )

    def test_hybrid_with_page_and_source_filter(self):
        out = self.retrieve(
            "hybrid", source_filter={"page": 1, "source_id": "notice-en"}
        )
        self.assertEqual(out["method"], "rrf")
        self.assertEqual(len(out["hits"]), 1)
        result = out["hits"][0]
        self.assertEqual(result["candidate"]["id"], "en-open")
        self.assertEqual(result["candidate"]["start"], 0)
        self.assertEqual(result["candidate"]["end"], len(result["candidate"]["text"]))
        self.assertEqual(
            {rank["channel"] for rank in result["source_ranks"]}, {"dense", "lexical"}
        )

    def test_multi_search_applies_time_window_before_both_limits(self):
        temporal = PostgresProvider(
            self.config.model_copy(
                update={
                    "id": "temporal",
                    "relation": "temporal",
                    "projected_annotations": True,
                }
            )
        )
        registry = ProviderRegistry([PostgresProvider(self.config), temporal])
        request = KnowledgeRequest(
            query=QUERY,
            searches=[
                {
                    "id": "document",
                    "provider_id": "fixture",
                    "search": {
                        "strategy": "lexical",
                        "query": QUERY,
                        "pool_size": 1,
                        "filters": {"source_id": "notice-en"},
                    },
                },
                {
                    "id": "media",
                    "provider_id": "temporal",
                    "search": {
                        "strategy": "hybrid",
                        "query": QUERY,
                        "pool_size": 2,
                        "vector": {"representation": REP, "values": [1, 0, 0]},
                        "filters": {"time_window": {"start": 3, "end": 4}},
                    },
                },
            ],
        )
        out = compose(request, registry)
        self.assertEqual(
            set(out["retrieval_order"]), {"en-open", "frame-in", "speech-in"}
        )
        self.assertEqual(
            out["stages"]["retrieval"]["list_sizes"],
            {
                "document:lexical": 1,
                "media:lexical": 2,
                "media:dense": 2,
            },
        )

    @unittest.skipUnless(
        os.getenv("MODEL_POOL_TEST_PG_ADMIN_DSN"), "Needs disposable admin"
    )
    def test_external_writer_only_creates_new_tables_or_reads_identical_content(self):
        from unittest.mock import patch
        from uuid import uuid4

        import psycopg

        from benchmarks import public_postgres_pilot as loader

        database = "model_pool_fixture"
        schema = "experiment_" + uuid4().hex
        candidate = {
            "id": "test-item",
            "text": "public",
            "source": {"source_id": "fixture", "revision": "r1"},
            "start": 2,
            "end": 8,
            "representation": REP.model_dump(),
            "embedding_processing": "fixture",
        }
        row = {"candidate": candidate, "vector": [1.0, 0.123456789, 0.5]}
        with (
            psycopg.connect(os.environ["MODEL_POOL_TEST_PG_ADMIN_DSN"]) as db,
            patch.object(loader, "SCHEMA", schema),
        ):
            self.assertEqual(
                db.execute(
                    "SELECT current_database(), to_regclass('fixture_knowledge.passages') IS NOT NULL"
                ).fetchone(),
                (database, True),
            )
            # The entire schema and its contents live only in this test transaction.
            with db.transaction(force_rollback=True):

                def setup(item, fresh):
                    loader.setup(
                        db,
                        database,
                        "fixture_reader",
                        {"sample": [item]},
                        relations={"sample": 3},
                        fresh=fresh,
                    )

                with self.assertRaisesRegex(ValueError, "existing evaluation schema"):
                    setup(row, True)
                setup(row, False)
                setup(row, False)
                with self.assertRaisesRegex(ValueError, "already exists"):
                    setup(row, True)
                with self.assertRaisesRegex(ValueError, "float32"):
                    setup({**row, "vector": [1, 0.2, 0.5]}, False)
                with self.assertRaisesRegex(ValueError, "Persisted evidence"):
                    setup(
                        {**row, "candidate": {**candidate, "start": 10, "end": 16}},
                        False,
                    )
                db.execute("SET LOCAL ROLE fixture_reader")
                self.assertEqual(loader.verify_rows(db, "sample", [row]), 1)
            self.assertIsNone(
                db.execute("SELECT to_regnamespace(%s)", (schema,)).fetchone()[0]
            )

    def test_incompatible_representation_and_empty_source(self):
        for changed in ({"revision": "other"}, {"representation_id": "other"}):
            with self.assertRaisesRegex(PoolError, "differs"):
                self.retrieve("dense", vector=REP.model_copy(update=changed))
        out = self.retrieve("lexical", source_filter={"source_id": "missing"})
        self.assertFalse(out["hits"])
        self.assertTrue(out["abstained"])
        self.assertTrue(
            self.retrieve("hybrid", source_filter={"section": "missing"})["abstained"]
        )

    def test_derivation_predicate_precedes_both_channel_limits(self):
        temporal = PostgresProvider(
            self.config.model_copy(
                update={
                    "id": "temporal",
                    "relation": "temporal",
                    "projected_annotations": True,
                }
            )
        )
        request = KnowledgeRequest(
            query=QUERY,
            provider_id="temporal",
            limit=1,
            search={
                "strategy": "hybrid",
                "query": QUERY,
                "pool_size": 1,
                "vector": {"representation": REP, "values": [1, 0, 0]},
                "filters": {
                    "derivation": "transcript",
                    "time_window": {"start": 3, "end": 4},
                },
            },
        )
        result = compose(request, ProviderRegistry([temporal]))
        self.assertEqual(result["hits"][0]["candidate"]["id"], "speech-in")
        self.assertEqual(
            {rank["channel"] for rank in result["hits"][0]["source_ranks"]},
            {"dense", "lexical"},
        )
        with self.assertRaises(PoolError) as err:
            self.retrieve("lexical", source_filter={"derivation": "ocr"})
        self.assertEqual(err.exception.code, "unsupported_filter")

    @unittest.skipUnless(
        os.getenv("MODEL_POOL_TEST_PG_ADMIN_DSN"), "Needs fixture admin DSN"
    )
    def test_write_capable_role_rejected(self):
        from pydantic import SecretStr

        config = self.config.model_copy(
            update={"dsn": SecretStr(os.environ["MODEL_POOL_TEST_PG_ADMIN_DSN"])}
        )
        self.registry = ProviderRegistry([PostgresProvider(config)])
        with self.assertRaisesRegex(PoolError, "read-only relation"):
            self.retrieve("lexical")

    @unittest.skipUnless(
        os.getenv("MODEL_POOL_TEST_LIVE_MODELS") == "1", "Needs installed models"
    )
    def test_hybrid_reranking_and_conflict_with_actual_models(self):
        out = self.retrieve(
            "hybrid",
            source_filter={"metadata": {"region": "north"}},
            rerank=True,
            claims=[
                {"id": "opening", "text": "The library opens at 08:00 on Saturdays."}
            ],
        )
        self.assertEqual(out["stages"]["rerank"]["status"], "ok", out["stages"])
        self.assertEqual(out["claims"][0]["status"], "conflicting_evidence")
        self.assertIn("en-open", out["claims"][0]["support"])
        self.assertIn("en-conflict", out["claims"][0]["contradiction"])

    @unittest.skipUnless(
        os.getenv("MODEL_POOL_TEST_LIVE_MODELS") == "1"
        and os.getenv("MODEL_POOL_TEST_PG_E5_FIXTURE") == "1"
        and os.getenv("MODEL_POOL_TEST_PG_ADMIN_DSN"),
        "Needs local E5 and the explicitly initialized disposable E5 relation",
    )
    def test_native_pdf_to_e5_pgvector_and_evidence(self):
        import base64
        import json
        import tempfile
        from pathlib import Path

        import psycopg
        from psycopg.types.json import Jsonb

        from model_pool_mcp.chunking import chunk
        from model_pool_mcp.contracts import Inputs, Request
        from model_pool_mcp.knowledge import encode_chunks
        from model_pool_mcp.knowledge_contracts import ChunkRequest, EncodeChunksRequest
        from model_pool_mcp.service import execute
        from scripts.make_test_documents import make_documents

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_documents(root)
            body = base64.b64encode((root / "native.pdf").read_bytes()).decode()
            page = execute(
                Request(
                    capabilities=["read_page"],
                    language="en",
                    inputs=Inputs(
                        page_order="scan",
                        file_b64=body,
                        file_type="pdf",
                    ),
                )
            )
        self.assertEqual(page["status"], "ok", page.get("error"))
        rows = chunk(
            ChunkRequest(
                segments=[
                    {
                        "id": "native-p1",
                        "text": page["result"]["text"],
                        "source": {
                            "source_id": "pdf-synthetic",
                            "document_id": "native",
                            "page": 1,
                        },
                    }
                ]
            )
        )["chunks"]
        indexed = encode_chunks(EncodeChunksRequest(chunks=rows, language="en"))
        self.assertEqual(indexed["status"], "ok", indexed.get("errors"))
        rep = indexed["representation"]
        with psycopg.connect(os.environ["MODEL_POOL_TEST_PG_ADMIN_DSN"]) as conn:
            flag = conn.execute(
                """SELECT current_database(), obj_description(
                    to_regclass('fixture_knowledge.e5_passages')
                )"""
            ).fetchone()
            self.assertEqual(
                flag, ("model_pool_fixture", "Model Pool disposable e5 fixture")
            )
            for entry in indexed["items"]:
                item = entry["candidate"]
                conn.execute(
                    """
                    INSERT INTO fixture_knowledge.e5_passages
                        (id, body, source, char_start, char_end, metadata,
                         representation_id, representation_revision, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CAST(%s AS public.vector))
                    ON CONFLICT (id) DO UPDATE SET
                        body = EXCLUDED.body, source = EXCLUDED.source,
                        char_start = EXCLUDED.char_start, char_end = EXCLUDED.char_end,
                        metadata = EXCLUDED.metadata, representation_id = EXCLUDED.representation_id,
                        representation_revision = EXCLUDED.representation_revision,
                        embedding = EXCLUDED.embedding
                """,
                    (
                        item["id"],
                        item["text"],
                        Jsonb(item["source"]),
                        item["start"],
                        item["end"],
                        Jsonb(item["metadata"]),
                        rep["representation_id"],
                        rep["revision"],
                        json.dumps(entry["vector"], allow_nan=False),
                    ),
                )
        query = "MODEL POOL TEST"
        query_embedding = execute(
            Request(
                capabilities=["embed"],
                language="en",
                inputs=Inputs(texts=[query], embedding_role="query"),
            )
        )
        self.assertEqual(query_embedding["status"], "ok", query_embedding.get("error"))
        result = query_embedding["result"]
        vector = {
            "representation": {
                "representation_id": result["representation_id"],
                "dimension": result["dimension"],
                "revision": query_embedding["operations"][0]["provenance"]["revision"],
            },
            "values": result["vectors"][0],
        }
        config = self.config.model_copy(
            update={
                "relation": "e5_passages",
                "representation": Representation(**rep),
            }
        )
        out = compose(
            KnowledgeRequest(
                query=query,
                provider_id="fixture",
                language="en",
                rerank=True,
                search={
                    "query": query,
                    "strategy": "hybrid",
                    "vector": vector,
                    "filters": {"source_id": "pdf-synthetic"},
                },
                claims=[{"id": "total", "text": "Total: 123.45 EUR"}],
            ),
            ProviderRegistry([PostgresProvider(config)]),
        )
        self.assertEqual(out["status"], "ok", out["stages"])
        self.assertEqual(out["method"], "rrf")
        self.assertEqual(out["hits"][0]["candidate"]["source"]["page"], 1)
        self.assertIn("123.45 EUR", out["hits"][0]["candidate"]["text"])
        self.assertTrue(out["claims"][0]["checks"])


@unittest.skipUnless(
    os.getenv("MODEL_POOL_TEST_PG_DSN"), "Requires disposable pgvector fixture"
)
class LivePostgresMcp(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_provider_discovery_and_search(self):
        import json
        import sys
        import tempfile
        from pathlib import Path

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "provider.json"
            config.write_text(
                json.dumps(
                    {
                        "id": "fixture",
                        "dsn": os.environ["MODEL_POOL_TEST_PG_DSN"],
                        "schema_name": "fixture_knowledge",
                        "relation": "passages",
                        "representation": REP.model_dump(),
                    }
                )
            )
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "model_pool_mcp.server"],
                env={**os.environ, "MODEL_POOL_PG_CONFIG": str(config)},
            )
            async with (
                stdio_client(params) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                capabilities = await session.call_tool("capabilities")
                providers = capabilities.structuredContent["knowledge"]["providers"]
                self.assertEqual(len(providers), 1)
                self.assertEqual(
                    set(providers[0]), {"id", "strategies", "representation"}
                )
                response = await session.call_tool(
                    "knowledge_v1",
                    {
                        "request": {
                            "query": QUERY,
                            "provider_id": "fixture",
                            "search": {
                                "query": QUERY,
                                "strategy": "lexical",
                                "filters": {"source_id": "notice-en"},
                            },
                        }
                    },
                )
                self.assertFalse(response.isError, response)
                data = response.structuredContent
                self.assertEqual(data["mode"], "provider")
                self.assertEqual(data["hits"][0]["candidate"]["source"]["page"], 1)
