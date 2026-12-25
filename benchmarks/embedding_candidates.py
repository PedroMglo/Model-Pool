"""Compare existing CPU encoders and a local Qwen3 checkpoint on matched Pirá inputs."""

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

from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import REVISION, groups, read_inputs, segments
from benchmarks.ranking_metrics import rank_metrics
from model_pool_mcp.chunking import chunk
from model_pool_mcp.knowledge_contracts import ChunkRequest
from model_pool_mcp.onnx_adapter import Engine
from model_pool_mcp.provision import digest

QWEN = "Qwen/Qwen3-Embedding-0.6B"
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
    expected = {
        "e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
        "paraphrase-minilm": "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
    }
    if manifest["revision"] != expected[arm]:
        raise ValueError(f"{arm} revision mismatch")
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
    return {
        lang: {
            "cases": len(rows),
            **{
                metric: statistics.mean(r[metric] for r in rows)
                for metric in ("recall", "mrr", "ndcg")
            },
        }
        for lang, rows in output.items()
    }, time.perf_counter() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--arm", required=True, choices=["e5-small", "paraphrase-minilm", "qwen3"]
    )
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--pira", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    chunks, questions = asyncio.run(fixture(args.pira))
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
    report = {
        "arm": args.arm,
        "checkpoint": QWEN if args.arm == "qwen3" else args.arm,
        "revision": revision,
        "sha256": hashes,
        "corpus_revision": REVISION,
        "fixture_sha256": hashlib.sha256(
            json.dumps([chunks, questions], sort_keys=True).encode()
        ).hexdigest(),
        "scope": "Pirá bilingual source holdout; same-language, distinct-parent cosine, float32 CPU",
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
