"""An external experiment on sentence boundaries, diversity and index cost.

Reuse the pinned Pirá split, question vectors and the original two indexes.
The client chooses source slices. Both atomic and final embeddings are
created by the same MCP capability with an exact expected representation.
No new model or server-side segmentation strategy is registered.
"""

import argparse
import asyncio
import itertools
import json
import math
import os
import re
import time
from collections import defaultdict
from pathlib import Path

from benchmarks import parallel_qa as qa
from benchmarks.campaign_report import paired
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.public_postgres_pilot import SCHEMA, setup, verify_rows
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge_ranking import prioritize_parents

TABLE = "pira_semantic_passages_v1"
SIZE = 520
OVERLAP = 64
DATABASE = "model_pool_fixture"


def sentences(text):
    """Exact slices. Long sentences are split at a space or capped."""
    start = 0
    ends = [match.end() for match in re.finditer(r'(?:[.!?]["”)]*\s+|\n+)', text)]
    for end in [*ends, len(text)]:
        while end - start > SIZE:
            offset = text.rfind(" ", start + SIZE // 2, start + SIZE)
            stop = offset + 1 if offset >= 0 else start + SIZE
            yield start, stop
            start = stop
        if start < end:
            yield start, end
            start = end


def cosine(left, right):
    return math.fsum(a * b for a, b in zip(left, right, strict=True)) / (
        math.hypot(*left) * math.hypot(*right)
    )


def windows(length, scores):
    """Least similar adjacent units within the second half of a legal window."""
    start = 0
    while start < length:
        end = min(length, start + SIZE)
        selected = "last"
        if end < length:
            candidates = [pos for pos in scores if start + SIZE // 2 <= pos <= end]
            if candidates:
                end = min(candidates, key=lambda pos: (scores[pos], -pos))
                selected = "adjacent_cosine"
            else:
                selected = "hard_limit"
        yield start, end, selected
        if end == length:
            break
        start = end - OVERLAP


def unit(segment, start, end):
    return {
        **segment,
        "id": f"{segment['id']}-{start}",
        "offset": start,
        "text": segment["text"][start:end],
    }


async def encode(session, segments, representation):
    items = []
    receipts = []
    begin = time.perf_counter()
    for part in qa.groups(segments, 64):
        out = await qa.checked_call(
            session,
            "chunk_v1",
            {"segments": part, "size": SIZE, "overlap": 0, "strategy": "fixed"},
        )
        if out["empty_segments"] or len(out["chunks"]) != len(part):
            raise ValueError("An input boundary changed")
        indexed = await qa.checked_call(
            session,
            "embed_chunks_v1",
            {
                "chunks": out["chunks"],
                "expected_representation": representation,
                "policy": POLICY.model_dump(),
            },
        )
        for source, row in zip(part, indexed["items"], strict=True):
            c = row["candidate"]
            if (
                source["offset"] != c["start"]
                or source["text"] != c["text"]
                or source["source"] != c["source"]
                or c["embedding_processing"] != "e5_passage_prefix"
            ):
                raise ValueError(
                    "Semantic index diverged from source positions or route"
                )
            items.append(row)
        receipts.append(indexed["execution"])
    return items, {
        "n": len(items),
        "characters": sum(len(r["candidate"]["text"]) for r in items),
        "elapsed_ms": sum(r["elapsed_ms"] for r in receipts),
        "wall_ms": round((time.perf_counter() - begin) * 1000, 3),
        "loads": sum(r["models_loaded"] for r in receipts),
        "peak_tree_rss_kib": max(r["peak_tree_rss_kib"] for r in receipts),
    }


async def prepare(folder, original):
    async with registered_mcp_session() as session:
        docs, locations, questions, receipts = await qa.read_inputs(session, folder)
        if receipts != original["csv"] or any(
            any(q[k] != saved[k] for k in q)
            for q, saved in zip(questions, original["questions"], strict=True)
        ):
            raise ValueError("Pinned CSV replay changed")
        previous = original["entries"][qa.TABLE]
        representation = previous[0]["candidate"]["representation"]
        if any(c["candidate"]["representation"] != representation for c in previous):
            raise ValueError(
                "Original corpus has more than one embedding representation"
            )
        sources = list(qa.segments(docs, locations, "semantic"))
        segments = [
            unit(s, a, b)
            for s in sources
            for a, b in sentences(s["text"])
            if s["text"][a:b].strip()
        ]
        atoms, cost = await encode(session, segments, representation)
        print("Atomic segments encoded", len(atoms), flush=True)
        vectors = defaultdict(list)
        for row in atoms:
            c = row["candidate"]
            vectors[c["source"]["document_id"]].append((c["start"], row["vector"]))
        counts = defaultdict(int)
        packed = []
        for source in sources:
            values = vectors[source["source"]["document_id"]]
            cuts = {
                start: cosine(a, b) for (_, a), (start, b) in itertools.pairwise(values)
            }
            text = source["text"]
            for start, end, kind in windows(len(text), cuts):
                counts[kind] += 1
                packed.append(unit(source, start, end))
        entries, final = await encode(session, packed, representation)
        return {
            "sha256": qa.SHA,
            "csv": receipts,
            "entries": {TABLE: entries},
            "costs": {"atoms": cost, "semantic": final},
            "boundaries": counts,
            "source_characters": sum(len(text) for text in docs.values()),
        }


def diversify(hits, vectors, *, relevance=0.7, k=qa.K):
    """Client-side MMR ablation. All hits are from one verified dense space."""
    chosen = []
    remaining = list(hits)
    while remaining and len(chosen) < k:

        def score(hit):
            vector = vectors[hit["candidate"]["id"]]
            penalty = max(
                (cosine(vector, vectors[c["candidate"]["id"]]) for c in chosen),
                default=0,
            )
            return (
                relevance * hit["source_ranks"][0]["raw_score"]
                - (1 - relevance) * penalty
            )

        winner = max(remaining, key=score)
        remaining.remove(winner)
        chosen.append(winner)
    return chosen


async def evaluate(reader, tables, queries):
    vectors = {
        r["candidate"]["id"]: r["vector"] for rows in tables.values() for r in rows
    }
    if len(vectors) != sum(map(len, tables.values())):
        raise ValueError("Repeated passage across indexes")
    results = []
    async with registered_mcp_session(
        reader, tables, profiles={t: qa.PROFILE for t in tables}
    ) as session:
        for q in queries:
            if q["answerability"] != "1.0":
                continue
            for strategy in ("fixed", "recursive", "semantic"):
                table = TABLE if strategy == "semantic" else qa.TABLE
                start = time.perf_counter()
                out = await qa.checked_call(
                    session,
                    "knowledge_v1",
                    {
                        "limit": qa.POOL,
                        "query": q["query"],
                        "provider_id": table,
                        "search": qa.route(q, "dense", chunks=strategy),
                    },
                )
                cost = (time.perf_counter() - start) * 1000
                hits = out["hits"]
                for variant in ("ranked", "distinct_parents", "mmr"):
                    begin = time.perf_counter()
                    selected = (
                        prioritize_parents(hits)[0]
                        if variant == "distinct_parents"
                        else diversify(hits, vectors)
                        if variant == "mmr"
                        else hits
                    )[: qa.K]
                    elapsed = round(cost + (time.perf_counter() - begin) * 1000, 3)
                    ids = [h["candidate"]["source"]["parent_id"] for h in selected]
                    results.append(
                        {
                            "id": q["id"],
                            "language": q["language"],
                            "arm": strategy + "_" + variant,
                            "elapsed_ms": elapsed,
                            **qa.scoring(ids, [q["parent"]], qa.K),
                        }
                    )
    return results


def validate_fixture(db):
    if (
        db.info.dbname != DATABASE
        or db.info.host not in ("127.0.0.1", "::1")
        or db.execute(
            "SELECT current_database(),to_regclass('fixture_knowledge.passages') IS NOT NULL"
        ).fetchone()
        != (DATABASE, True)
    ):
        raise ValueError("Use the disposable loopback reference database")


def compare(original, bundle, *, create=False):
    import psycopg

    from benchmarks.public_retrieval_campaign import audit_reader

    if bundle["sha256"] != qa.SHA or bundle["csv"] != original["csv"]:
        raise ValueError("Pinned CSV mismatch")
    reader = os.environ["MODEL_POOL_TEST_PG_DSN"]
    with psycopg.connect(reader, connect_timeout=3) as db:
        db.execute("SET TRANSACTION READ ONLY")
        validate_fixture(db)
        if db.info.user != "fixture_reader":
            raise ValueError("Expected disposable reader")
    audit_reader(reader, DATABASE, original["entries"])
    if create:
        with psycopg.connect(
            os.environ["MODEL_POOL_TEST_PG_ADMIN_DSN"], connect_timeout=3
        ) as writer:
            validate_fixture(writer)
            writer.execute("SET LOCAL lock_timeout='2s'")
            writer.execute("SET LOCAL statement_timeout='10s'")
            setup(
                writer,
                DATABASE,
                "fixture_reader",
                bundle["entries"],
                relations={TABLE: 384},
                fresh=True,
            )
    with psycopg.connect(reader, connect_timeout=3) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='8s'")
        if db.execute(
            "SELECT has_table_privilege(current_user,%s,'INSERT,DELETE,UPDATE,TRUNCATE')",
            (f"{SCHEMA}.{TABLE}",),
        ).fetchone() != (False,):
            raise ValueError("Expected a read-only projection")
        verify_rows(db, TABLE, bundle["entries"][TABLE])
    rows = asyncio.run(
        evaluate(
            reader, {**original["entries"], **bundle["entries"]}, original["questions"]
        )
    )
    if len(rows) != 78 * 9:
        raise ValueError("Missing or repeated question arm")
    return {
        "definition": {
            "size": SIZE,
            "overlap": OVERLAP,
            "ranked": qa.POOL,
            "k": qa.K,
            "mmr_relevance": 0.7,
        },
        "sha256": qa.SHA,
        "source_characters": bundle["source_characters"],
        "boundaries": bundle["boundaries"],
        "costs": bundle["costs"],
        "prepare": bundle["resources"],
        "summary": qa.summary(rows),
        "pairs": {
            name: paired(rows, "recursive_ranked", name)
            for name in sorted({r["arm"] for r in rows})
            if name != "recursive_ranked"
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--create-new-fixture-table", action="store_true")
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    if not args.output and (not args.prepare or args.create_new_fixture_table):
        parser.error(
            "Choose --prepare, and supply --output to run disposable database tests"
        )
    original = json.loads((args.folder / "pira-stdio.json").read_text())
    if original["sha256"] != qa.SHA or list(original["entries"]) != [qa.TABLE]:
        raise ValueError("Expected the pinned Pirá index")
    if args.prepare:
        with measured(device=args.measure_device) as resources:
            bundle = asyncio.run(prepare(args.folder, original))
        bundle["resources"] = resources
        args.index.write_text(json.dumps(bundle, allow_nan=False) + "\n")
    else:
        bundle = json.loads(args.index.read_text())
    if args.output:
        with measured(device=args.measure_device) as resources:
            report = compare(original, bundle, create=args.create_new_fixture_table)
        report["resources"] = resources
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
