"""Literal references can refine one authorized retrieval scope, at most once."""

import threading
import unittest

from pydantic import ValidationError

from model_pool_mcp.errors import PoolError
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import (
    Candidate,
    KnowledgeRequest,
    ProviderDescription,
    VectorCollection,
)
from model_pool_mcp.knowledge_ranking import score_collection

REP = {"representation_id": "test-v1", "revision": "e1", "dimension": 2}
ROUTE = {"modality": "text", "processing": "symmetric"}
PROFILE = {"queries": [ROUTE], "indexed": [ROUTE]}
VECTOR = {"values": [1, 0], "representation": REP, **ROUTE}


def row(key, y, *, mentions=(), revision="v1", scope="local", **fields):
    origin = {
        "source_id": key,
        "document_id": "doc-" + key,
        "revision": revision,
        "modality": "text",
    }
    text = "Ver tabela " + " e ".join(mentions) + "."
    candidate = {
        "id": key,
        "text": text,
        "source": origin,
        "metadata": {"scope": scope},
        "derivation": "native_text",
        "embedding_processing": "symmetric",
        "representation": REP,
        **fields,
    }
    if mentions:
        candidate["source_links"] = [
            {
                "source_id": k,
                "document_id": "doc-" + k,
                "revision": "v1",
                "quote": k,
                "start": text.index(k, 11),
            }
            for k in mentions
        ]
    return {"candidate": candidate, "vector": [1, y]}


def material():
    return [
        row("start", 0, mentions=["second"]),
        row("aside", 0.5),
        *(row("noise" + str(i), 1 + i) for i in range(10)),
        row("second", 50, mentions=["third"]),
        row("third", 60),
    ]


def local(items, **extra):
    return KnowledgeRequest(
        collections=[
            {"id": "test", "vector_profile": PROFILE, "query": VECTOR, "items": items}
        ],
        **extra,
    )


class Reader:
    def __init__(self, items, *, on_lookup=None):
        self.items = VectorCollection(
            id="dense", query=VECTOR, vector_profile=PROFILE, items=items
        )
        self.calls = []
        self.on_lookup = on_lookup

    def describe(self):
        return ProviderDescription(
            id="only", strategies=["dense"], representation=REP, vector_profile=PROFILE
        )

    def search(self, request):
        self.calls.append(request)
        rank = score_collection(self.items, request.filters)
        if self.on_lookup and len(self.calls) > 1:
            rank = self.on_lookup(self, rank)
        return [rank.model_copy(update={"hits": rank.hits[: request.pool_size]})]


def remote(filters=None, **extra):
    return KnowledgeRequest(
        provider_id="only",
        limit=4,
        search={
            "strategy": "dense",
            "vector": VECTOR,
            "filters": filters or {},
            "pool_size": 16,
        },
        **extra,
    )


class LinkContractTests(unittest.TestCase):
    def test_literal_offset_and_target_revision_required(self):
        seed = row("A", 0, mentions=["Málaga"])["candidate"]
        link = seed["source_links"][0]
        self.assertEqual(Candidate.model_validate(seed).source_links[0].quote, "Málaga")
        for change in (
            {"quote": "Malaga"},
            {"revision": " "},
            {"start": 10},
            {"start": True},
            {"start": 12},
            {"quote": " "},
            {"provider_id": "other"},
            {"source_id": "bad scope"},
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                Candidate.model_validate({**seed, "source_links": [{**link, **change}]})
        for change in (
            {"source_links": [link, link]},
            {"text": None},
            {"source": {"source_id": "x"}},
        ):
            with self.assertRaises(ValidationError):
                Candidate.model_validate({**seed, **change})

    def test_bounded_and_unambiguous_mode(self):
        obj = remote().model_dump(exclude_none=True)
        for option in (
            {"seeds": 3},
            {"targets": 5},
            {"per_target": 0},
            {"seeds": True},
            {"hops": 2},
        ):
            with self.assertRaises(ValidationError):
                remote(follow_references=option)
        with self.assertRaises(ValidationError):
            KnowledgeRequest(
                **{**obj, "search": {**obj["search"], "pool_size": 9}},
                follow_references={},
            )
        with self.assertRaises(ValidationError):
            KnowledgeRequest(
                provider_id="only",
                query="x",
                search={"query": "x", "strategy": "lexical"},
                follow_references={},
            )
        with self.assertRaises(ValidationError):
            KnowledgeRequest(
                rankings=[{"id": "one", "channel": "provided", "hits": []}],
                follow_references={},
            )
        first = local(material()).collections[0]
        with self.assertRaises(ValidationError):
            KnowledgeRequest(
                collections=[first, first.model_copy(update={"id": "two"})],
                follow_references={},
            )


class ReferenceTrialTests(unittest.TestCase):
    def test_one_hop_provider_parity_and_disabled_default(self):
        reader = Reader(material())
        registry = ProviderRegistry([reader])
        base = compose(remote(), registry)
        self.assertNotIn("reference_expansion", base["stages"])
        self.assertEqual(len(reader.calls), 1)
        self.assertNotIn("second", [h["candidate"]["id"] for h in base["hits"]])
        actual = compose(remote(follow_references={}), registry)
        projected = compose(
            local(material(), follow_references={}, limit=4), ProviderRegistry()
        )
        self.assertEqual(actual["hits"], projected["hits"])
        self.assertEqual(actual["method"], "rrf")
        stage = actual["stages"]["reference_expansion"]
        self.assertEqual([r.pool_size for r in reader.calls], [16, 8, 2])
        self.assertEqual(stage["primary_count"], 8)
        self.assertEqual(stage["paths"][0]["candidate_ids"], ["second"])
        self.assertEqual(stage["paths"][0]["origin_id"], "start")
        self.assertEqual(stage["paths"][0]["link"]["quote"], "second")
        self.assertEqual(reader.calls[-1].filters.document_id, "doc-second")
        self.assertEqual(reader.calls[-1].filters.revision, "v1")
        self.assertEqual(reader.calls[0].vector, reader.calls[-1].vector)
        ids = [h["candidate"]["id"] for h in actual["hits"]]
        self.assertIn("second", ids)
        self.assertNotIn("third", ids)

    def test_scopes_are_intersections_and_missing_is_explicit(self):
        for filters in ({"source_id": "start"}, {"document_id": "doc-start"}):
            reader = Reader(material())
            result = compose(
                remote(filters, follow_references={}), ProviderRegistry([reader])
            )
            self.assertEqual(len(reader.calls), 1)
            self.assertEqual(result["stages"]["reference_expansion"]["paths"], [])
        for other in ({"revision": "v0"}, {"scope": "external"}):
            items = material()[:-2] + [row("second", 50, **other)]
            reader = Reader(items)
            out = compose(
                remote({"metadata": {"scope": "local"}}, follow_references={}),
                ProviderRegistry([reader]),
            )
            self.assertEqual(reader.calls[-1].filters.metadata, {"scope": "local"})
            self.assertEqual(
                out["stages"]["reference_expansion"]["paths"][0]["status"], "no_match"
            )
            self.assertEqual(out["method"], "supplied_order")

    def test_unreliable_anchor_is_not_followed(self):
        for change in (
            {"derivation": "model_inference"},
            {"quality": {"truncated": "true"}},
        ):
            items = material()
            items[0]["candidate"].update(change)
            reader = Reader(items)
            compose(remote(follow_references={}), ProviderRegistry([reader]))
            self.assertEqual(len(reader.calls), 1)

    def test_no_self_repeat_or_excess_lookups(self):
        items = material()
        items[0] = row(
            "start", 0, mentions=["start", "second", "third", "noise8", "noise9"]
        )
        items[1] = row("aside", 0.5, mentions=["second", "noise5"])
        reader = Reader(items)
        out = compose(remote(follow_references={}), ProviderRegistry([reader]))
        self.assertEqual(
            [x.filters.source_id for x in reader.calls[1:]],
            ["second", "third", "noise8", "noise9"],
        )
        self.assertEqual(out["stages"]["reference_expansion"]["linked_count"], 4)
        self.assertLessEqual(sum(x.pool_size for x in reader.calls), 16)

    def test_partial_identity_cannot_revisit_a_seed_or_reuse_a_slot(self):
        items = material()
        items[0] = row("start", 0, mentions=["start", "second"])
        items[1] = row("aside", 0.5, mentions=["second"])
        for link in items[0]["candidate"]["source_links"]:
            del link["document_id"]
        reader = Reader(items)
        out = compose(remote(follow_references={}), ProviderRegistry([reader]))
        self.assertEqual([x.filters.source_id for x in reader.calls[1:]], ["second"])
        self.assertEqual(out["stages"]["reference_expansion"]["linked_count"], 1)

    def test_different_documents_in_one_source_are_separate_targets(self):
        items = material()
        items[0] = row("start", 0, mentions=["second", "third"])
        for link in items[0]["candidate"]["source_links"]:
            link["source_id"] = "start"
        for item in items[-2:]:
            item["candidate"]["source"]["source_id"] = "start"
        reader = Reader(items)
        compose(remote(follow_references={}), ProviderRegistry([reader]))
        self.assertEqual(
            [x.filters.document_id for x in reader.calls[1:]],
            ["doc-second", "doc-third"],
        )

    def test_failed_follow_up_is_visible_and_cannot_clear_abstention(self):
        def timeout(reader, rank):
            raise PoolError("provider_timeout", "test")

        out = compose(
            remote(follow_references={}),
            ProviderRegistry([Reader(material(), on_lookup=timeout)]),
        )
        self.assertEqual(out["status"], "partial")
        self.assertTrue(out["abstained"])
        self.assertEqual(
            out["stages"]["reference_expansion"]["paths"][0]["code"], "provider_timeout"
        )

    def test_cancellation_and_provider_lies_are_rejected(self):
        def leak(reader, rank):
            return score_collection(reader.items, reader.calls[0].filters)

        cancelled = threading.Event()

        def cancel(reader, rank):
            cancelled.set()
            return rank

        for function, code in (
            (leak, "invalid_output"),
            (cancel, "deadline_or_cancelled"),
        ):
            with self.assertRaises(PoolError) as caught:
                compose(
                    remote(follow_references={}),
                    ProviderRegistry([Reader(material(), on_lookup=function)]),
                    cancelled=cancelled,
                )
            self.assertEqual(caught.exception.code, code)
