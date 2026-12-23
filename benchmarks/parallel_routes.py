"""Encode UNER sentence pairs via isolated, identity-pinned MCP sessions."""

import argparse
import asyncio
import hashlib
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from benchmarks import parallel_entities as entities
from benchmarks import parallel_qa as qa
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.report_contexts import charges
from benchmarks.resource_probe import measured
from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.policy import verify_models

MODELS = {
    "prefix": ("e5-small", "614241f622f53c4eeff9890bdc4f31cfecc418b3"),
    "symmetric": ("paraphrase-minilm", "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"),
}
TABLES = {k: f"uner_pud_{k}_v1" for k in MODELS}
ROUTE = [{"modality": "text", "processing": "paraphrase_symmetric"}]
PROFILES = {
    TABLES["prefix"]: qa.PROFILE,
    TABLES["symmetric"]: {"queries": ROUTE, "indexed": ROUTE},
}


def identity(language, text):
    return hashlib.sha256(f"{language}\0{text}".encode()).hexdigest()


def source_items(corpora):
    # Passage IDs and ranking order are independent of the bitext pair labels.
    result = []
    for lang, corpus in corpora.items():
        revision = entities.release(lang)["sha256"]
        for row in corpus.values():
            key = identity(lang, row["text"])
            result.append(
                {
                    "id": key,
                    "source": {
                        "source_id": lang,
                        "revision": revision,
                        "modality": "text",
                        "segment_id": key,
                        "provenance": {"view": "sentence_lines"},
                    },
                    "start": row["start"],
                    "end": row["start"] + len(row["text"]),
                    "text": row["text"],
                    "derivation": "native_text",
                    "metadata": {"language": lang},
                }
            )
    if len({r["id"] for r in result}) != len(result):
        raise ValueError("Repeated sentence")
    return sorted(result, key=lambda r: r["id"])


async def prepare(folder, route):
    model, revision = MODELS[route]
    verify_models([model])
    if (installed(candidate(model)) or {}).get("revision") != revision:
        raise ValueError("Unrecognised local revision")
    candidates = source_items(entities.documents(folder))
    questions = [{"query": c["text"], "alternative": None} for c in candidates]
    profile = PROFILES[TABLES[route]]
    async with registered_mcp_session() as session:
        query_cost = charges(await qa.batch_queries(session, questions))
        rep = questions[0]["query_vector"]["representation"]
        if rep["revision"] != revision or rep["dimension"] != 384:
            raise ValueError("Unexpected query space")
        passages = []
        costs = []
        for i, batch in enumerate(qa.groups(candidates, 64), 1):
            out = await qa.checked_call(
                session,
                "embed_chunks_v1",
                {
                    "chunks": batch,
                    "expected_representation": rep,
                    "policy": qa.POLICY.model_dump(),
                },
            )
            passages.extend(out["items"])
            costs.append(out["execution"])
            if i % 4 == 0:
                print(route, i, "batches", len(passages), flush=True)
    queries = {}
    for expected, record, query in zip(candidates, passages, questions, strict=True):
        c = record["candidate"]
        vec = query["query_vector"]
        if (
            not all(c[k] == v for k, v in expected.items() if k != "source")
            or not all(c["source"][k] == v for k, v in expected["source"].items())
            or c["representation"] != vec["representation"]
            or c["representation"] != rep
            or c["embedding_processing"] != profile["indexed"][0]["processing"]
            or vec["processing"] != profile["queries"][0]["processing"]
            or route == "symmetric"
            and vec["values"] != record["vector"]
        ):
            raise ValueError("Batch identity, content or route mismatch")
        queries[c["id"]] = vec
    return {
        "schema_version": 1,
        "route": route,
        "representation": rep,
        "queries": queries,
        "entries": passages,
        "preparation": {"query": query_cost, "passage": charges(costs)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--symmetric-store",
        type=Path,
        help="Existing isolated operator research root containing only the pinned symmetric model",
    )
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="model-pool-symmetric-") as home:
        env = {"MODEL_POOL_MINILM_RESEARCH": "0"}
        route = "prefix"
        if args.symmetric_store:
            route = "symmetric"
            name = MODELS[route][0]
            target = Path(home) / "models"
            target.mkdir()
            (target / name).symlink_to(
                (args.symmetric_store / "models" / name).resolve(strict=True)
            )
            env.update(MODEL_POOL_HOME=home, MODEL_POOL_MINILM_RESEARCH="1")
        with (
            patch.dict(os.environ, env),
            measured(device=args.measure_device) as resources,
        ):
            data = asyncio.run(prepare(args.folder, route))
    args.output.write_text(
        json.dumps({**data, "resources": resources}, allow_nan=False)
    )


if __name__ == "__main__":
    main()
