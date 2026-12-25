"""Install two isolated databases on the explicitly selected disposable cluster.

Operator-only commands. No reader receives a server administration connection.
Existing objects are immutable. No SQL, credentials or paths in the MCP request.
"""

import argparse
import os

from benchmarks.public_postgres_pilot import SCHEMA, setup, verify_rows

BASE = "model_pool_fixture"
READER = "fixture_reader"
DOCS = "model_pool_complex_docs"
MEDIA = "model_pool_complex_media"
HELP_PROJECTIONS = {
    ("e5-small", 384): "gnome_help_e5_v1",
    ("paraphrase-minilm", 384): "gnome_help_minilm_v1",
    ("qwen3", 384): "gnome_help_qwen384_v1",
    ("qwen3", 1024): "gnome_help_qwen1024_v1",
}
MARKER = "Model Pool disposable cross-source qualification v1"
# Limit targets in both directions. No command line SQL or object names.
TARGETS = {
    DOCS: {
        "hotpot_public_evidence_v1": 384,
        "hotpot_public_links_v1": 384,
        "complex_documents_v1": 384,
        "complex_records_v1": 384,
        "tatqa_dev_v1": 384,
        "tatqa_mapped_v1": 384,
        "tatqa_holdout_v1": 384,
        "uner_pud_prefix_v1": 384,
        "uner_pud_symmetric_v1": 384,
        "read_again_csv_v1": 384,
        **{table: width for (_, width), table in HELP_PROJECTIONS.items()},
    },
    MEDIA: {
        "complex_timeline_v1": 384,
        "complex_frames_v1": 512,
        "esc10_encoder_holdout_v1": 512,
        "esc10_texture_holdout_v1": 58,
        "read_again_ocr_v1": 384,
        "read_again_frame_v1": 512,
        "minds_audio_published_v1": 384,
        "minds_audio_automatic_v1": 384,
        "minds_audio_known_v1": 384,
        "minds_audio_encoder_v1": 512,
    },
}


def connection(database, *, admin=False):
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    if database != BASE and database not in TARGETS:
        raise ValueError("Unknown fixture")
    source = os.environ[
        "MODEL_POOL_TEST_PG_ADMIN_DSN" if admin else "MODEL_POOL_TEST_PG_DSN"
    ]
    info = conninfo_to_dict(source)
    if (
        info.get("host") not in {"127.0.0.1", "::1"}
        or info.get("dbname") != BASE
        or info.get("user") != ("postgres" if admin else READER)
        or info.get("service")
        or info.get("hostaddr")
        or info.get("options")
        or not info.get("port", "").isdigit()
    ):
        raise ValueError("Use the disposable loopback reference fixture only")
    return make_conninfo(source, dbname=database, connect_timeout=3)


def validate(db, name):
    if (
        name not in TARGETS
        or db.info.dbname != name
        or db.execute("""SELECT shobj_description(oid,'pg_database')
            FROM pg_database WHERE datname=current_database()""").fetchone()
        != (MARKER,)
    ):
        raise ValueError("Expected the marked disposable database")


def create():
    import psycopg
    from psycopg import sql

    with psycopg.connect(connection(BASE, admin=True), autocommit=True) as db:
        if db.execute(
            """SELECT current_database(),to_regclass('fixture_knowledge.passages') IS NOT NULL,
            to_regclass('fixture_knowledge.temporal') IS NOT NULL,rolsuper,rolcreaterole,rolcreatedb,
            rolreplication,rolbypassrls FROM pg_roles WHERE rolname=%s""",
            (READER,),
        ).fetchone() != (BASE, True, True, False, False, False, False, False):
            raise ValueError("Expected the isolated knowledge fixture")
        if db.execute(
            "SELECT datname FROM pg_database WHERE datname=ANY(%s)", (list(TARGETS),)
        ).fetchall():
            raise ValueError("Targets already exist. Reuse the read-only projections")
        for name in TARGETS:
            target = sql.Identifier(name)
            db.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(target))
            with db.transaction():
                db.execute(
                    sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                        target, sql.Literal(MARKER)
                    )
                )
                db.execute(
                    sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(target)
                )
                db.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                        target, sql.Identifier(READER)
                    )
                )
            with psycopg.connect(connection(name, admin=True)) as created:
                validate(created, name)
                created.execute("CREATE EXTENSION vector WITH SCHEMA public")
            with psycopg.connect(connection(name)) as reader:
                reader.execute("SET TRANSACTION READ ONLY")
                validate(reader, name)
                if reader.execute("""SELECT current_user, has_database_privilege(current_user,
                        current_database(),'CREATE,TEMPORARY')""").fetchone() != (
                    READER,
                    False,
                ):
                    raise ValueError("Unexpected reader privileges")
            print("Created isolated database", name, flush=True)


def provision(name, tables, *, insert=False):
    """No mutation on ordinary reads. Provision only immutable, explicit test projections."""
    import psycopg
    from psycopg import sql

    if not tables or name not in TARGETS or not tables.keys() <= TARGETS[name].keys():
        raise ValueError("Unexpected table scope")
    if insert:
        with psycopg.connect(connection(name, admin=True)) as db:
            db.execute("SET LOCAL lock_timeout='2s'")
            db.execute("SET LOCAL statement_timeout='10s'")
            validate(db, name)
            relations = {k: TARGETS[name][k] for k in tables}
            setup(db, name, READER, tables, relations=relations)
    reader = connection(name)
    with psycopg.connect(reader) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        validate(db, name)
        for key, rows in tables.items():
            ref = sql.Identifier(SCHEMA, key).as_string(db)
            if db.execute(
                """SELECT current_user,has_schema_privilege(current_user,%s,'CREATE'),
                has_table_privilege(current_user,%s,'SELECT'),
                has_table_privilege(current_user,%s,'INSERT,DELETE,UPDATE,TRUNCATE,REFERENCES,TRIGGER'),
                has_any_column_privilege(current_user,%s,'INSERT,UPDATE')""",
                (SCHEMA, ref, ref, ref),
            ).fetchone() != (READER, False, True, False, False):
                raise ValueError("Missing or excessive privileges")
            verify_rows(db, key, rows)
    return reader


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--create-new-fixture-databases", action="store_true", required=True
    )
    parser.parse_args()
    create()
