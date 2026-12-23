"""External writer and read-only validator for the public-document/media pilot."""

import argparse
import hashlib
import json
import math
import statistics
import time
from pathlib import Path

from model_pool_mcp.contracts import Policy
from model_pool_mcp.errors import PoolError
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import (
    Candidate,
    CandidateAnnotations,
    KnowledgeRequest,
    SearchRequest,
)
from model_pool_mcp.providers.postgres import PostgresConfig, PostgresProvider

SCHEMA = "model_pool_eval_v1"
RELATIONS = {"text_passages": 384, "visual_evidence": 512}
MARKER = "Model Pool public multimodal bounded evaluation v1"
POLICY = Policy(max_threads=2, max_mib=6144, max_seconds=45)


def verify_rows(db, name, rows):
    """Match the entire candidate projection and every pgvector float32 value."""
    import struct

    from psycopg import sql

    ref = sql.Identifier(SCHEMA, name)
    records = db.execute(
        sql.SQL("""
        SELECT id,body,source,char_start,char_end,metadata,annotations,
               representation_id,representation_revision,embedding::text
          FROM {} ORDER BY id COLLATE "C" LIMIT %s
    """).format(ref),
        (len(rows) + 1,),
    )
    for row, stored in zip(
        sorted(rows, key=lambda r: r["candidate"]["id"]), records, strict=True
    ):
        candidate = Candidate.model_validate(row["candidate"])
        attributes = candidate.model_dump(
            mode="json",
            include=set(CandidateAnnotations.model_fields),
            exclude_none=True,
        )
        rep = candidate.representation
        if not rep or stored[:-1] != (
            candidate.id,
            candidate.text,
            candidate.source.model_dump(mode="json", exclude_none=True),
            candidate.start,
            candidate.end,
            candidate.metadata,
            attributes,
            rep.representation_id,
            rep.revision,
        ):
            raise ValueError("Persisted evidence differs from the submitted corpus")
        values = json.loads(stored[-1])
        if (
            len(row["vector"]) != rep.dimension
            or len(values) != rep.dimension
            or struct.pack(f"!{rep.dimension}f", *values)
            != struct.pack(f"!{rep.dimension}f", *row["vector"])
        ):
            raise ValueError("Vector value differs from pgvector float32 projection")
    return len(rows)


def setup(
    admin, expected_database, reader, tables, *, relations=RELATIONS, fresh=False
):
    from psycopg import sql
    from psycopg.types.json import Jsonb

    if admin.execute("SELECT current_database()").fetchone()[0] != expected_database:
        raise ValueError("Unexpected evaluation database")
    exists, comment = admin.execute(
        "SELECT to_regnamespace(%s) IS NOT NULL, obj_description(to_regnamespace(%s), 'pg_namespace')",
        (SCHEMA, SCHEMA),
    ).fetchone()
    if exists and comment != MARKER:
        raise ValueError("Evaluation schema belongs to another workload")
    if not exists:
        if fresh:
            raise ValueError(
                "Fresh-table experiments require an existing evaluation schema"
            )
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(SCHEMA)))
        admin.execute(
            sql.SQL("COMMENT ON SCHEMA {} IS {}").format(
                sql.Identifier(SCHEMA), sql.Literal(MARKER)
            )
        )
        admin.execute(
            sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(
                sql.Identifier(SCHEMA)
            )
        )
        admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                sql.Identifier(SCHEMA), sql.Identifier(reader)
            )
        )
    if admin.execute(
        "SELECT has_schema_privilege(%s, %s, 'USAGE'), has_schema_privilege(%s, %s, 'CREATE')",
        (reader, SCHEMA, reader, SCHEMA),
    ).fetchone() != (True, False):
        raise ValueError("Use an existing reader with schema USAGE only")

    if tables.keys() != relations.keys():
        raise ValueError("Unexpected evaluation relations")
    for name, dimension in relations.items():
        table = sql.Identifier(SCHEMA, name)
        # Existing projections are immutable. Replays can only read a
        # complete, marked relation whose contents agree with the inputs.
        status = admin.execute(
            "SELECT relkind, obj_description(oid, 'pg_class') FROM pg_class WHERE oid=to_regclass(%s)",
            (table.as_string(admin),),
        ).fetchone()
        if status:
            if fresh or status != ("r", MARKER):
                raise ValueError("Evaluation table already exists. Reuse it read-only")
            verify_rows(admin, name, tables[name])
            continue
        if len({r["candidate"]["id"] for r in tables[name]}) != len(tables[name]):
            raise ValueError("Duplicate candidate in fresh dataset")
        admin.execute(
            sql.SQL("""
            CREATE TABLE {} (
                id text PRIMARY KEY,
                body text CHECK (char_length(body) BETWEEN 1 AND 1200),
                source jsonb NOT NULL,
                char_start bigint,
                char_end bigint,
                metadata jsonb NOT NULL,
                annotations jsonb NOT NULL,
                search_text tsvector GENERATED ALWAYS AS
                    (to_tsvector('simple'::regconfig, coalesce(body, ''))) STORED,
                representation_id text NOT NULL,
                representation_revision text NOT NULL,
                embedding public.vector({}) NOT NULL
            )
        """).format(table, sql.Literal(dimension))
        )
        admin.execute(
            sql.SQL("COMMENT ON TABLE {} IS {}").format(table, sql.Literal(MARKER))
        )
        admin.execute(sql.SQL("REVOKE ALL ON TABLE {} FROM PUBLIC").format(table))
        admin.execute(
            sql.SQL("GRANT SELECT ON {} TO {}").format(table, sql.Identifier(reader))
        )
        for row in tables[name]:
            candidate = Candidate.model_validate(row["candidate"])
            rep = candidate.representation
            if (
                rep is None
                or rep.dimension != dimension
                or len(row["vector"]) != dimension
            ):
                raise ValueError(
                    "Candidate belongs to another evaluation representation"
                )
            annotations = CandidateAnnotations.model_validate(
                candidate.model_dump(include=set(CandidateAnnotations.model_fields))
            )
            admin.execute(
                sql.SQL("""
                INSERT INTO {} (id, body, source, char_start, char_end, metadata, annotations,
                                representation_id, representation_revision, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, CAST(%s AS public.vector))
                """).format(table),
                (
                    candidate.id,
                    candidate.text,
                    Jsonb(candidate.source.model_dump(mode="json", exclude_none=True)),
                    candidate.start,
                    candidate.end,
                    Jsonb(candidate.metadata),
                    Jsonb(annotations.model_dump(exclude_none=True)),
                    rep.representation_id,
                    rep.revision,
                    json.dumps(row["vector"], allow_nan=False),
                ),
            )
        admin.execute(
            sql.SQL("CREATE INDEX {} ON {} USING gin (search_text)").format(
                sql.Identifier(f"{name}_fts"), table
            )
        )


def registry(reader_dsn, tables):
    providers = []
    for name in RELATIONS:
        rep = tables[name][0]["candidate"]["representation"]
        if any(row["candidate"]["representation"] != rep for row in tables[name]):
            raise ValueError("Evaluation relation has mixed representation identities")
        providers.append(
            PostgresProvider(
                PostgresConfig(
                    id=name,
                    dsn=reader_dsn,
                    schema_name=SCHEMA,
                    relation=name,
                    representation=rep,
                    projected_annotations=True,
                )
            )
        )
    text = providers[0].config
    providers.append(
        PostgresProvider(
            text.model_copy(
                update={
                    "id": "text_any_terms",
                    "lexical_query_mode": "any_terms",
                }
            )
        )
    )
    return ProviderRegistry(providers)


def metrics(out, gold, label, k):
    selected = [row["candidate"]["id"] for row in out["hits"][:k]]
    relevance = [int(item in gold) for item in selected]
    reciprocal = next((1 / pos for pos, hit in enumerate(relevance, 1) if hit), 0)
    dcg = sum(gain / math.log2(pos + 2) for pos, gain in enumerate(relevance))
    ideal = sum(1 / math.log2(pos + 2) for pos in range(min(k, len(gold))))
    first = out["hits"][0]["candidate"] if out["hits"] else None
    return {
        "recall": sum(relevance) / len(gold),
        "precision": sum(relevance) / k,
        "mrr": reciprocal,
        "ndcg": dcg / ideal,
        "rank_one": bool(relevance and relevance[0]),
        "rank_one_label": first["metadata"].get("topic") if first else None,
        "query_label": label,
        "rank_one_time": first["source"].get("timestamp_start") if first else None,
        "candidate_count": len(out["hits"]),
    }


def run_queries(bundle, reader, *, k=3):
    tables = bundle["entries"]
    samples = []
    arms = [
        ("text_passages", None, bundle["text_queries"], "lexical", False),
        ("text_passages", None, bundle["text_queries"], "dense", False),
        ("text_passages", None, bundle["text_queries"], "hybrid", False),
        ("text_passages", None, bundle["text_queries"], "hybrid", True),
        ("text_any_terms", None, bundle["text_queries"], "lexical", False),
        ("text_any_terms", None, bundle["text_queries"], "hybrid", False),
        ("visual_evidence", "image", bundle["visual_queries"], "dense", False),
        ("visual_evidence", "video", bundle["visual_queries"], "dense", False),
    ]
    if bundle.get("image_queries"):
        for target in ("image", "text"):
            arms.append(
                ("visual_evidence", target, bundle["image_queries"], "dense", False)
            )
    if bundle.get("audio_queries"):
        arms.append(("text_passages", "audio", bundle["audio_queries"], "dense", False))
    for provider, modality, queries, strategy, rerank in arms:
        for query in queries:
            text = query["query"]
            label = query["label"]
            gold = {
                row["candidate"]["id"]
                for row in tables[
                    "text_passages" if provider == "text_any_terms" else provider
                ]
                if row["candidate"]["metadata"].get("topic") == label
                and (
                    modality is None
                    or row["candidate"]["source"].get("modality") == modality
                )
                and row["candidate"]["id"] != query.get("exclude_id")
            }
            if not gold:
                raise ValueError("Query has no labeled evidence")
            search = {
                "strategy": strategy,
                "query": text,
                "vector": query["vector"] if strategy != "lexical" else None,
                "filters": {
                    "modality": modality,
                    "metadata": {"evaluation_batch": bundle["evaluation_batch"]},
                },
            }
            started = time.perf_counter()
            if "exclude_id" in query:
                ranks = reader.retrieve(provider, SearchRequest(**search))
                ranks = [
                    rank.model_copy(
                        update={
                            "hits": [
                                row
                                for row in rank.hits
                                if row.candidate.id != query["exclude_id"]
                            ],
                        }
                    )
                    for rank in ranks
                ]
                request = KnowledgeRequest(rankings=ranks, limit=k)
            else:
                request = KnowledgeRequest(
                    query=text,
                    search=search,
                    provider_id=provider,
                    limit=k,
                    rerank=rerank,
                    language=query["language"],
                    policy=POLICY,
                )
            out = compose(request, reader)
            samples.append(
                {
                    "provider": provider,
                    "modality": modality,
                    "query_modality": query["vector"]["modality"],
                    "strategy": strategy,
                    "rerank": rerank,
                    "language": query["language"],
                    "status": out["status"],
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                    **metrics(out, gold, label, k),
                }
            )
    return samples


def aggregate(samples):
    groups = {}
    for sample in samples:
        key = "/".join(
            str(sample[k])
            for k in ("provider", "modality", "query_modality", "strategy", "rerank")
        )
        groups.setdefault(key, []).append(sample)
    return {
        key: {
            "n": len(rows),
            **{
                metric: statistics.mean(row[metric] for row in rows)
                for metric in ("recall", "precision", "mrr", "ndcg", "rank_one")
            },
            "p50_ms": statistics.median(row["elapsed_ms"] for row in rows),
            "p95_ms": sorted(row["elapsed_ms"] for row in rows)[
                math.ceil(0.95 * len(rows)) - 1
            ],
        }
        for key, rows in groups.items()
    }


def verify_boundaries(admin_dsn, reader_dsn, bundle):
    import psycopg

    reader = registry(reader_dsn, bundle["entries"])
    probe = bundle["visual_queries"][0]
    request = SearchRequest(
        strategy="dense", query=probe["query"], vector=probe["vector"]
    )
    mixed = request.model_copy(
        update={
            "vector": SearchRequest(
                strategy="dense",
                vector=bundle["text_queries"][0]["vector"],
            ).vector
        }
    )
    try:
        reader.retrieve("visual_evidence", mixed)
    except PoolError as exc:
        if exc.code != "representation_mismatch":
            raise
    else:
        raise AssertionError("Mismatched representation accepted")

    admin_reader = registry(admin_dsn, bundle["entries"])
    try:
        admin_reader.retrieve("visual_evidence", request)
    except PoolError as exc:
        if exc.code != "provider_permissions":
            raise
    else:
        raise AssertionError("Writer accepted by the read-only adapter")

    with psycopg.connect(reader_dsn, connect_timeout=3) as check:
        result = check.execute(
            """
            SELECT current_setting('server_version'), (SELECT extversion FROM pg_extension WHERE extname='vector'),
                   has_schema_privilege(current_user, %s, 'CREATE'),
                   has_table_privilege(current_user, %s, 'SELECT')
        """,
            (SCHEMA, f"{SCHEMA}.visual_evidence"),
        ).fetchone()
        if result[2:] != (False, True):
            raise AssertionError("Evaluation reader privileges differ")
    return {
        "postgres": result[0],
        "pgvector": result[1],
        "mismatch_rejected": True,
        "writer_rejected": True,
        "reader_select_only": True,
    }


def run(admin_dsn, reader_dsn, database, bundle):
    import psycopg

    with psycopg.connect(reader_dsn, connect_timeout=3) as reader:
        selected, role = reader.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
        if selected != database:
            raise ValueError("Reader and writer select different databases")
    table_content = json.dumps(
        bundle["entries"], sort_keys=True, allow_nan=False
    ).encode()
    batch = hashlib.sha256(table_content).hexdigest()[:20]
    bundle["evaluation_batch"] = batch
    for rows in bundle["entries"].values():
        for row in rows:
            row["candidate"]["metadata"]["evaluation_batch"] = batch
    with psycopg.connect(admin_dsn, connect_timeout=3) as admin:
        admin.execute("SET LOCAL lock_timeout = '2s'")
        admin.execute("SET LOCAL statement_timeout = '10s'")
        setup(admin, database, role, bundle["entries"])
    reader = registry(reader_dsn, bundle["entries"])
    boundary = verify_boundaries(admin_dsn, reader_dsn, bundle)
    samples = run_queries(bundle, reader)
    return {
        "schema_version": 1,
        "boundary": boundary,
        "evaluation_batch": batch,
        "sample_counts": {name: len(rows) for name, rows in bundle["entries"].items()},
        "summary": aggregate(samples),
        "samples": samples,
        "public_sources": bundle["public_sources"],
        "image_results": bundle.get("image_results", []),
        "video_results": bundle.get("video_results", []),
        "audio_results": bundle.get("audio_results", []),
        "audio_video_alignment": bundle.get("audio_video_alignment", []),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-dsn-file", required=True, type=Path)
    parser.add_argument("--reader-dsn-file", required=True, type=Path)
    parser.add_argument("--expected-database", required=True)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = run(
        args.admin_dsn_file.read_text().strip(),
        args.reader_dsn_file.read_text().strip(),
        args.expected_database,
        json.loads(args.input.read_text()),
    )
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
