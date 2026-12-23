"""Public-data operator harness. No database writes from the MCP process."""

import argparse
import asyncio
import json
import time
from pathlib import Path

from benchmarks import acoustic_windows as sound
from benchmarks import citation_retrieval as claims
from benchmarks import crossmodal_images as vision
from benchmarks import parallel_qa as qa
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.public_postgres_pilot import MARKER, SCHEMA, setup, verify_rows
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge_contracts import EncodedItem, VectorProfile

RELATIONS = {qa.TABLE: 384, claims.TABLE: 384, vision.TABLE: 512, sound.TABLE: 58}
PROFILES = {
    qa.TABLE: qa.PROFILE,
    claims.TABLE: qa.PROFILE,
    vision.TABLE: vision.PROFILE,
    sound.TABLE: sound.PROFILE,
}


def datasets(root):
    def get(name):
        return json.loads((root / name).read_text())

    pira, scifact, audio = (
        get("pira-stdio.json"),
        get("scifact.json"),
        get("esc-batched.json"),
    )
    images = [get("visual-inputs.json"), get("held-inputs.json")]
    if (
        pira["sha256"] != qa.SHA
        or scifact["sha256"] != claims.ARCHIVE["sha256"]
        or any(group["source_sha256"] != vision.COCO_CHECKSUM for group in images)
        or not audio["batched"]
        or not images[1].get("held_out")
        or images[0].get("held_out")
    ):
        raise ValueError("Mismatched public benchmark inputs")
    items = []
    for group in images:
        cohort = "held" if group.get("held_out") else "initial"
        for row in group["entries"][vision.TABLE]:
            row["candidate"].setdefault("metadata", {})["cohort"] = cohort
            items.append(row)
    tables = {
        **pira["entries"],
        **scifact["entries"],
        **audio["entries"],
        vision.TABLE: items,
    }
    expected = {qa.TABLE: 1729, claims.TABLE: 936, vision.TABLE: 120, sound.TABLE: 60}
    if {name: len(rows) for name, rows in tables.items()} != expected:
        raise ValueError("Unexpected table count or public cohort size")
    for name, rows in tables.items():
        route = VectorProfile.model_validate(PROFILES[name])
        identity = rows[0]["candidate"]["representation"]
        if len({r["candidate"]["id"] for r in rows}) != len(rows):
            raise ValueError("Repeated candidate")
        for row in rows:
            c = EncodedItem.model_validate(row).candidate
            row["candidate"] = c.model_dump(mode="json", exclude_none=True)
            if (
                not route.accepts_item(c)
                or c.representation.dimension != RELATIONS[name]
                or c.representation.model_dump() != identity
            ):
                raise ValueError("Incompatible provider input")
    return tables, (pira, scifact, images, audio)


def provision(db, database, reader, tables):
    db.execute("SET LOCAL lock_timeout = '2s'")
    db.execute("SET LOCAL statement_timeout = '15s'")
    setup(db, database, reader, tables, relations=RELATIONS, fresh=True)


def audit_reader(dsn, database, tables):
    import psycopg
    from psycopg import sql

    facts = {}
    with psycopg.connect(dsn, connect_timeout=3) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout = '8s'")
        if db.execute(
            """SELECT current_database(),current_setting('transaction_read_only'),
            has_schema_privilege(current_user,%s,'CREATE'),
            obj_description(to_regnamespace(%s),'pg_namespace')""",
            (SCHEMA, SCHEMA),
        ).fetchone() != (database, "on", False, MARKER):
            raise ValueError("Expected read-only public benchmark scope")
        for name, rows in tables.items():
            ref = sql.Identifier(SCHEMA, name)
            if db.execute(
                """SELECT has_table_privilege(current_user,%s,'SELECT'),
                has_table_privilege(current_user,%s,'INSERT,UPDATE,DELETE,TRUNCATE'),
                has_any_column_privilege(current_user,%s,'INSERT,UPDATE'),
                obj_description(to_regclass(%s),'pg_class')""",
                (ref.as_string(db),) * 4,
            ).fetchone() != (True, False, False, MARKER):
                raise ValueError("Expected a marked relation and SELECT only")
            count = verify_rows(db, name, rows)
            facts[name] = {
                "rows": count,
                "dimension": RELATIONS[name],
                "select_only": True,
                "provenance_checked": True,
            }
    return facts


async def boundaries(session, inputs):
    pira, _, photos, audio = inputs
    vector = vision.as_query(audio["queries"][0]["item"])
    for mutated in (
        {**vector, "processing": "unrelated"},
        {**vector, "modality": "text"},
        {**vector, "representation": {**vector["representation"], "revision": "other"}},
        {
            **vector,
            "representation": {
                **vector["representation"],
                "representation_id": "unrelated",
            },
        },
        {
            **vector,
            "representation": {**vector["representation"], "dimension": 3},
            "values": [1, 0, 0],
        },
    ):
        reply = await session.call_tool(
            "knowledge_v1",
            {
                "request": {
                    "provider_id": sound.TABLE,
                    "search": {"strategy": "dense", "vector": mutated},
                }
            },
        )
        if (
            reply.isError
            or reply.structuredContent["errors"][0]["code"] != "representation_mismatch"
        ):
            raise ValueError("Expected representation mismatch before retrieval")
    clip = audio["entries"][sound.TABLE][4]
    target = clip["candidate"]
    start = target["source"]["timestamp_start"]
    query = {
        "strategy": "dense",
        "vector": vector,
        "pool_size": 1,
        "filters": {
            "modality": "audio",
            "source_id": target["source"]["source_id"],
            "derivation": "direct_observation",
            "time_window": {"start": start, "end": start + 5},
        },
    }
    located = await qa.checked_call(
        session,
        "knowledge_v1",
        {"provider_id": sound.TABLE, "search": query, "limit": 1},
    )
    if [hit["candidate"]["id"] for hit in located["hits"]] != [target["id"]]:
        raise ValueError("Wrong audio interval")
    image_query = vision.as_query(photos[0]["entries"][vision.TABLE][-1])
    question = pira["questions"][0]
    routes = [
        {"id": "audio", "provider_id": sound.TABLE, "search": query},
        {
            "id": "image",
            "provider_id": vision.TABLE,
            "search": {
                "strategy": "dense",
                "vector": image_query,
                "pool_size": 1,
                "filters": {"modality": "image"},
            },
        },
        {
            "id": "document",
            "provider_id": qa.TABLE,
            "search": qa.route(question, "hybrid", pool=1),
        },
    ]
    fused = await qa.checked_call(
        session,
        "knowledge_v1",
        {"searches": routes, "fusion": "independent_rankings", "limit": 4},
    )
    if {i["candidate"]["source"]["modality"] for i in fused["hits"]} != {
        "text",
        "image",
        "audio",
    }:
        raise ValueError("Lost modality in independent provider search")
    empty = await session.call_tool(
        "knowledge_v1",
        {
            "request": {
                "provider_id": qa.TABLE,
                "query": question["query"],
                "search": {
                    **qa.route(question, "hybrid"),
                    "filters": {"source_id": "no-such-source"},
                },
            }
        },
    )
    if (
        empty.isError
        or not empty.structuredContent.get("abstained")
        or empty.structuredContent.get("hits")
    ):
        raise ValueError("Missing abstention on a scoped empty result")
    return {
        "mismatch_rejections": 5,
        "time_filter_before_limit": True,
        "independent_fusion": True,
        "empty_scope_abstained": True,
    }


async def evaluate(reader, tables, inputs, *, sample=False):
    pira, scifact, photos, audio = inputs
    started = time.perf_counter()
    results = {"sample": sample}
    async with registered_mcp_session(reader, tables, profiles=PROFILES) as session:
        results["boundaries"] = await boundaries(session, inputs)
        print("Route checks passed", flush=True)
        results["photos"] = []
        for group in photos:
            rows = await vision.pg_search(session, group, sample=sample)
            results["photos"].append(
                {
                    "held_out": group.get("held_out", False),
                    "cases": len(rows),
                    "summary": vision.summarize(rows),
                }
            )
        print("Image probes complete", flush=True)
        temporal = await sound.evaluate(session, audio, provider=True)
        differences = sum(
            a["ranked"] != b["ranked"]
            for a, b in zip(temporal, audio["reference"], strict=True)
        )
        results["audio"] = {
            "cases": len(temporal),
            "order_differences": differences,
            "summary": vision.summarize(temporal),
        }
        print("Audio probes complete", flush=True)
        rows = await qa.run_queries(session, pira, sample=sample)
        results["pira"] = qa.report(pira, rows)
        print("Bilingual retrieval complete", flush=True)
        rows, verdicts = await claims.evaluate(session, scifact, sample=sample)
        results["claims"] = claims.report(scifact, rows, verdicts)
        results["claim_cases"] = verdicts
        results["claim_retrieval"] = rows
        print("Citation review complete", flush=True)
    results["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return results


def run(
    reader, database, tables, inputs, output, *, sample=False, measure_device=False
):
    facts = audit_reader(reader, database, tables)
    with measured(device=measure_device) as resources:
        results = asyncio.run(evaluate(reader, tables, inputs, sample=sample))
    results.update(providers=facts, resources=resources)
    output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    return results


def fixture_reader(tables, *, create=False):
    """Bootstrap or reuse a marked test fixture without production DSN files."""
    import psycopg

    from benchmarks.complex_databases import BASE, READER, connection
    from benchmarks.semantic_segmentation import validate_fixture

    reader = connection(BASE)
    with psycopg.connect(reader) as db:
        db.execute("SET TRANSACTION READ ONLY")
        validate_fixture(db)
        if db.info.user != READER:
            raise ValueError("Unexpected reader")
    if create:
        with psycopg.connect(connection(BASE, admin=True)) as db:
            db.execute("SET LOCAL lock_timeout='2s'")
            db.execute("SET LOCAL statement_timeout='15s'")
            validate_fixture(db)
            if db.execute(
                "SELECT to_regclass('fixture_knowledge.temporal') IS NOT NULL,"
                "rolsuper,rolcreaterole,rolcreatedb,rolreplication,rolbypassrls "
                "FROM pg_roles WHERE rolname=%s",
                (READER,),
            ).fetchone() != (True, False, False, False, False, False):
                raise ValueError("Unexpected disposable roles or missing fixture")
            setup(db, BASE, READER, tables, relations=RELATIONS)
    return reader


def parse_args(argv=None):
    from benchmarks.complex_databases import BASE

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--reader-dsn-file", type=Path)
    target.add_argument("--fixture", action="store_true")
    parser.add_argument("--expected-database")
    provisioner = parser.add_mutually_exclusive_group()
    provisioner.add_argument("--create-new-with-admin-file", type=Path)
    provisioner.add_argument("--create-new-fixture-tables", action="store_true")
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args(argv)
    if args.fixture:
        if args.expected_database or args.create_new_with_admin_file:
            parser.error(
                "The disposable fixture takes no database or administrator file"
            )
        args.expected_database = BASE
    elif args.create_new_fixture_tables or not args.expected_database:
        parser.error(
            "An explicit reader file requires a named database and no fixture flags"
        )
    return args


def main():
    import psycopg

    args = parse_args()
    tables, inputs = datasets(args.folder)
    reader = (
        fixture_reader(tables, create=args.create_new_fixture_tables)
        if args.fixture
        else args.reader_dsn_file.read_text().strip()
    )
    if args.create_new_with_admin_file:
        with psycopg.connect(reader, connect_timeout=3) as db:
            db.execute("SET TRANSACTION READ ONLY")
            role, db_name = db.execute(
                "SELECT current_user,current_database()"
            ).fetchone()
            if db_name != args.expected_database:
                raise ValueError("Unexpected reader target")
        with psycopg.connect(
            args.create_new_with_admin_file.read_text().strip(), connect_timeout=3
        ) as db:
            provision(db, args.expected_database, role, tables)
    run(
        reader,
        args.expected_database,
        tables,
        inputs,
        args.output,
        sample=args.sample,
        measure_device=args.measure_device,
    )


if __name__ == "__main__":
    main()
