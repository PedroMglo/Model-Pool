"""Compare existing CPU encoders and a local Qwen3 checkpoint on matched inputs."""

import argparse
import asyncio
import hashlib
import json
import os
import resource
import statistics
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np

from benchmarks import complex_databases as db
from benchmarks.campaign_report import timing
from benchmarks.help_pages import pages
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import PROFILE, REVISION, groups, read_inputs, segments
from benchmarks.public_postgres_pilot import SCHEMA
from benchmarks.ranking_metrics import rank_metrics
from model_pool_mcp.chunking import chunk
from model_pool_mcp.knowledge_contracts import ChunkRequest
from model_pool_mcp.onnx_adapter import Engine
from model_pool_mcp.provision import digest

QWEN = "Qwen/Qwen3-Embedding-0.6B"
ONNX_CHECKPOINTS = {
    "e5-small": (
        "intfloat/multilingual-e5-small",
        "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    ),
    "paraphrase-minilm": (
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
    ),
}
REV = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
WEIGHTS = {
    "config.json": 727,
    "model.safetensors": 1191586416,
    "tokenizer.json": 11423705,
    "tokenizer_config.json": 9706,
}
PINS = {
    "model.safetensors": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
    "tokenizer.json": "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a",
}
BATCH = 16
THREADS = 4
K = 4
QUERY_INSTRUCTION = (
    "Given a web search query, retrieve relevant passages that answer the query"
)


def help_fixture():
    root = Path("/usr/share/help")
    locales = {
        lang: pages(root / folder / "gnome-help")
        for lang, folder in (("pt", "pt"), ("en", "C"))
    }
    shared = locales["pt"].keys() & locales["en"].keys()
    ordered = sorted(
        shared,
        key=lambda key: hashlib.sha256(f"paired-help-v1:{key}".encode()).digest(),
    )
    targets = [
        key
        for key in ordered
        if all(
            len(title.split()) >= 3 and title.casefold() not in body.casefold()
            for title, body, _ in (items[key] for items in locales.values())
        )
    ][:32]
    if len(targets) != 32:
        raise ValueError("Expected 32 paired GNOME Help topics")
    selected = targets + [key for key in ordered if key not in targets][:24]
    inputs, questions = [], []
    for lang, items in locales.items():
        for key in selected:
            title, body, revision = items[key]
            inputs.append(
                {
                    "id": f"{lang}-{key}",
                    "source": {
                        "source_id": "gnome-help",
                        "document_id": f"{lang}-{key}",
                        "parent_id": key,
                        "revision": revision,
                        "modality": "text",
                    },
                    "text": body,
                    "derivation": "native_text" if lang == "en" else "translated_text",
                    "metadata": {"language": lang},
                }
            )
            if key in targets:
                questions.append({"language": lang, "query": title, "parent": key})
    chunks = []
    for batch in groups(inputs, 16):
        chunks.extend(
            chunk(ChunkRequest(segments=batch, size=260, overlap=32))["chunks"]
        )
    return chunks, questions


async def fixture(folder):
    async with registered_mcp_session() as session:
        docs, locations, questions, _ = await read_inputs(session, folder)
    eligible = [q for q in questions if q["answerability"] == "1.0"]
    parents = {q["parent"] for q in eligible}
    targets = sorted(
        parents, key=lambda p: hashlib.sha256(f"paired-v1:{p}".encode()).digest()
    )[:12]
    other = {p for p, _ in docs} - parents
    distractors = sorted(
        other, key=lambda p: hashlib.sha256(f"paired-v1:{p}".encode()).digest()
    )[:12]
    keep = set(targets + distractors)
    selected = {key: value for key, value in docs.items() if key[0] in keep}
    chunks = []
    for batch in groups(list(segments(selected, locations, "recursive")), 16):
        result = chunk(
            ChunkRequest(segments=batch, strategy="recursive", size=260, overlap=32)
        )
        chunks.extend(result["chunks"])
    return chunks, [q for q in eligible if q["parent"] in keep]


def onnx_encoder(directory, arm):
    manifest = json.loads((directory / "manifest.json").read_text())
    snapshot = directory / "snapshot"
    hashes = {name: digest(snapshot / name) for name in manifest["files"]}
    if hashes != manifest["sha256"]:
        raise ValueError(f"{arm} artifact mismatch")
    if (manifest["source"], manifest["revision"]) != ONNX_CHECKPOINTS[arm]:
        raise ValueError(f"{arm} checkpoint mismatch")
    started = time.perf_counter()
    engine = Engine(snapshot, THREADS, {Path(name).name: name for name in hashes})
    engine.symmetric = arm == "paraphrase-minilm"
    return (
        lambda texts, role: {
            384: engine.run(
                "embed", {"texts": texts, "embedding_role": role}, "multilingual"
            )["vectors"]
        },
        manifest["revision"],
        hashes,
        time.perf_counter() - started,
    )


def qwen_encoder(directory):
    for name, size in WEIGHTS.items():
        if (directory / name).stat().st_size != size:
            raise ValueError(f"Unexpected size for {name}")
    hashes = {name: digest(directory / name) for name in WEIGHTS}
    if any(hashes[name] != expected for name, expected in PINS.items()):
        raise ValueError("Qwen artifact mismatch")
    started = time.perf_counter()
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(THREADS)
    tokenizer = AutoTokenizer.from_pretrained(
        directory, padding_side="left", local_files_only=True, trust_remote_code=False
    )
    model = AutoModel.from_pretrained(
        directory,
        dtype=torch.float32,
        use_safetensors=True,
        local_files_only=True,
        trust_remote_code=False,
    ).eval()

    @torch.inference_mode()
    def encode(texts, role):
        if role == "query":
            texts = [f"Instruct: {QUERY_INSTRUCTION}\nQuery:{text}" for text in texts]
        inputs = tokenizer(texts, padding=True, truncation=False, return_tensors="pt")
        if (
            inputs["input_ids"].shape[1] > 512
            or not inputs["attention_mask"][:, -1].all()
        ):
            raise ValueError(
                "Qwen input outside the measured padding and context limits"
            )
        pooled = model(**inputs, use_cache=False).last_hidden_state[:, -1]
        if pooled.shape[1] != 1024:
            raise ValueError("Unexpected Qwen embedding width")
        # Matryoshka slices are taken before L2 normalization.
        return {
            width: torch.nn.functional.normalize(pooled[:, :width], dim=1).numpy()
            for width in (1024, 384)
        }

    return encode, REV, hashes, time.perf_counter() - started


def measured(encode, texts, role):
    vectors, latencies = {}, []
    for batch in groups(texts, BATCH):
        started = time.perf_counter()
        result = encode(batch, role)
        latencies.append(time.perf_counter() - started)
        for width, rows in result.items():
            vectors.setdefault(width, []).extend(rows)
    for width, rows in vectors.items():
        values = np.asarray(rows, dtype=np.float32)
        if values.shape != (len(texts), width) or not np.allclose(
            np.linalg.norm(values, axis=1), 1.0, atol=1e-5
        ):
            raise ValueError("Invalid embedding output")
        vectors[width] = values
    return vectors, {
        "batches": timing([ms * 1000 for ms in latencies]),
        "items_per_second": len(texts) / sum(latencies),
    }


def score(queries, passages, questions, chunks):
    started = time.perf_counter()
    output = {"en": [], "pt": []}
    for vector, question in zip(queries, questions, strict=True):
        lang = question["language"]
        rows = np.argsort(-(passages @ vector), kind="stable")
        parents = list(
            dict.fromkeys(
                chunks[i]["source"]["parent_id"]
                for i in rows
                if chunks[i]["metadata"]["language"] == lang
            )
        )
        output[lang].append(rank_metrics(parents, {question["parent"]: 1}, K))
    return summarize(output), time.perf_counter() - started


def summarize(output):
    return {
        lang: {
            "cases": len(rows),
            **{
                metric: statistics.mean(r[metric] for r in rows)
                for metric in ("recall", "mrr", "ndcg")
            },
        }
        for lang, rows in output.items()
    }


def projection(arm, revision, width):
    if arm == "qwen3":
        source = QWEN
        suffix = f"torch-fp32:instruction-last-token-mrl-{width}-l2-v1"
        routes = ("qwen3_retrieval_instruction", "qwen3_passage")
    else:
        source = ONNX_CHECKPOINTS[arm][0]
        if arm == "e5-small":
            suffix = "onnx-fp32:e5-mean-l2-v1"
            routes = (
                PROFILE["queries"][0]["processing"],
                PROFILE["indexed"][0]["processing"],
            )
        else:
            suffix = "onnx-fp32:paraphrase-mean-l2-128-v1"
            routes = ("paraphrase_symmetric", "paraphrase_symmetric")
    representation = {
        "representation_id": f"{source}@{revision}:{suffix}",
        "revision": revision,
        "dimension": width,
    }
    return representation, {
        key: [{"modality": "text", "processing": processing}]
        for key, processing in zip(("queries", "indexed"), routes, strict=True)
    }


async def postgres_score(arm, revision, width, queries, passages, questions, chunks):
    import psycopg

    table = db.HELP_PROJECTIONS[arm, width]
    representation, profile = projection(arm, revision, width)
    rows = [
        {
            "candidate": {
                **item,
                "representation": representation,
                "embedding_processing": profile["indexed"][0]["processing"],
            },
            "vector": vector.tolist(),
        }
        for item, vector in zip(chunks, passages, strict=True)
    ]
    tables = {table: rows}
    reader = db.provision(db.DOCS, tables, insert=True)
    with psycopg.connect(reader) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        versions = conn.execute(
            "SELECT current_setting('server_version'),extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone()
        total_bytes, index_bytes = conn.execute(
            "SELECT pg_total_relation_size(%s::regclass),pg_indexes_size(%s::regclass)",
            (f"{SCHEMA}.{table}", f"{SCHEMA}.{table}"),
        ).fetchone()

    methods = ["dense", "hybrid"]
    if arm == "e5-small":
        methods.append("lexical")
    scores = {method: {"pt": [], "en": []} for method in methods}
    latencies = {method: [] for method in methods}
    inventory = {item["id"]: item for item in chunks}
    async with registered_mcp_session(
        reader, tables, profiles={table: profile}
    ) as session:
        for pos, (values, question) in enumerate(zip(queries, questions, strict=True)):
            lang = question["language"]
            vector = {
                "representation": representation,
                **profile["queries"][0],
                "values": values.tolist(),
            }
            request = {
                "query": question["query"],
                "provider_id": table,
                "selection": "distinct_parents",
                "limit": K,
                "search": {
                    "query": question["query"],
                    "filters": {"metadata": {"language": lang}},
                    "pool_size": 64,
                },
            }
            if pos == 0:
                # Even matrices of the same width must remain distinct.
                other = {**representation, "revision": "incompatible-revision"}
                wrong = {
                    **request,
                    "search": {
                        **request["search"],
                        "strategy": "dense",
                        "vector": {**vector, "representation": other},
                    },
                }
                reply = await session.call_tool("knowledge_v1", {"request": wrong})
                out = reply.structuredContent
                if (
                    reply.isError
                    or not out
                    or out["status"] != "error"
                    or out.get("hits")
                    or out["errors"][0]["code"] != "representation_mismatch"
                ):
                    raise ValueError("An incompatible representation crossed the route")
            offset = pos % len(methods)
            for method in methods[offset:] + methods[:offset]:
                search = {**request["search"], "strategy": method}
                if method != "lexical":
                    search["vector"] = vector
                started = time.perf_counter()
                reply = await session.call_tool(
                    "knowledge_v1", {"request": {**request, "search": search}}
                )
                latencies[method].append((time.perf_counter() - started) * 1000)
                out = reply.structuredContent
                if (
                    reply.isError
                    or not out
                    or out["status"]
                    not in (
                        ("ok", "insufficient_evidence")
                        if method == "lexical"
                        else ("ok",)
                    )
                ):
                    raise ValueError(f"{table} {method} search failed: {out}")
                parents = []
                for hit in out.get("hits", []):
                    item = hit["candidate"]
                    expected = inventory[item["id"]]
                    source = {
                        key: value
                        for key, value in item["source"].items()
                        if value is not None
                    }
                    if (
                        item["metadata"]["language"] != lang
                        or source != expected["source"]
                        or any(
                            item[key] != expected[key]
                            for key in ("text", "start", "end")
                        )
                    ):
                        raise ValueError(
                            "Language filter or retrieved provenance changed"
                        )
                    parents.append(source["parent_id"])
                if len(parents) != len(set(parents)):
                    raise ValueError("Duplicate parent returned")
                scores[method][lang].append(
                    rank_metrics(parents, {question["parent"]: 1}, K)
                )
    return {
        "representation": representation,
        "relation": f"{SCHEMA}.{table}",
        "postgres": versions[0],
        "pgvector": versions[1],
        "total_bytes": total_bytes,
        "index_bytes": index_bytes,
        "projection_verified": len(rows),
        "incompatible_representation_rejected": True,
        "strategies": {
            method: {
                "languages": summarize(scores[method]),
                "elapsed_ms": timing(latencies[method]),
            }
            for method in methods
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--arm", required=True, choices=["e5-small", "paraphrase-minilm", "qwen3"]
    )
    parser.add_argument("--model", required=True, type=Path)
    corpus = parser.add_mutually_exclusive_group(required=True)
    corpus.add_argument("--pira", type=Path)
    corpus.add_argument("--gnome-help", action="store_true")
    parser.add_argument("--postgres", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    if args.postgres and not args.gnome_help:
        parser.error("--postgres requires --gnome-help")
    chunks, questions = (
        help_fixture() if args.gnome_help else asyncio.run(fixture(args.pira))
    )
    encode, revision, hashes, load_seconds = (
        qwen_encoder(args.model)
        if args.arm == "qwen3"
        else onnx_encoder(args.model, args.arm)
    )
    passages, passage_cost = measured(encode, [c["text"] for c in chunks], "passage")
    queries, query_cost = measured(encode, [q["query"] for q in questions], "query")
    results = {}
    for width in passages:
        scores, seconds = score(queries[width], passages[width], questions, chunks)
        results[width] = {"ranking_seconds": seconds, "languages": scores}
        if args.postgres:
            results[width]["postgres"] = asyncio.run(
                postgres_score(
                    args.arm,
                    revision,
                    width,
                    queries[width],
                    passages[width],
                    questions,
                    chunks,
                )
            )
    report = {
        "arm": args.arm,
        "checkpoint": QWEN if args.arm == "qwen3" else args.arm,
        "revision": revision,
        "sha256": hashes,
        "corpus_revision": "gnome-help-paired-v1" if args.gnome_help else REVISION,
        "fixture_sha256": hashlib.sha256(
            json.dumps([chunks, questions], sort_keys=True).encode()
        ).hexdigest(),
        "scope": (
            "GNOME Help PT-PT and EN title-to-excerpt source retrieval"
            if args.gnome_help
            else "Pirá bilingual source holdout"
        )
        + "; same-language, distinct-parent cosine, float32 CPU",
        "runtime": {
            name: version(name)
            for name in (
                ("torch", "transformers")
                if args.arm == "qwen3"
                else ("onnxruntime", "tokenizers")
            )
        },
        "k": K,
        "threads": THREADS,
        "batch_size": BATCH,
        "passages": len(chunks),
        "queries": len(questions),
        "load_seconds": load_seconds,
        "peak_process_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "passage_cost": passage_cost,
        "query_cost": query_cost,
        "dimensions": results,
    }
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
