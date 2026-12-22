"""Paired MultiNLI transfer. Keep labels out of the MCP, seal predictions before scoring."""

import asyncio
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK

from model_pool_mcp.catalog import root
from model_pool_mcp.graph import validate
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "inference-transfer"
ARCHIVE = BASE / "pairnli/1/dist" / WHEEL
READER = BASE / "Q05/reader/bin/python"
PLAN = HERE / "inference-transfer-plan.json"
SOURCES = HERE / "inference-sources.json"
MODEL = "nli-minilm"
REV = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
N = 9832
LABELS = ["entailment", "neutral", "contradiction"]
LIMITS = {
    "max_steps": 64,
    "max_seconds": 90,
    "max_threads": 1,
    "max_mib": 3072,
    "include_intermediate": True,
}
JOBS = 4
PROTOCOL = "2025-11-25"


def save(path, data):
    with path.open("x") as stream:
        print(json.dumps(data, sort_keys=True, allow_nan=False, indent=2), file=stream)


def read(path):
    return json.loads(path.read_bytes())


def plan():
    verify()
    wheel = digest(ARCHIVE)
    require(
        check_install(ARCHIVE, wheel) == 56 and network() == NETWORK,
        "Installed offline candidate",
    )
    sources = read(SOURCES)
    for lang in ("pt", "en"):
        spec = sources[lang]
        f = WORK / lang / spec["file"]
        require(
            f.stat().st_size == spec["bytes"] and digest(f) == spec["sha256"], "Source"
        )
    model = verify_artifacts(MODEL)
    require(model["status"] == "ok" and model["revision"] == REV, "Model revision")
    return {
        "protocol": LOCK,
        "transport": PROTOCOL,
        "installed": wheel,
        "engine": fingerprint(),
        "provider": MODEL,
        "revision": REV,
        "manifest": digest(root() / "models" / MODEL / "manifest.json"),
        "network": network(),
        "python": sys.version.split()[0],
        "reader": "pyarrow 26.0.1",
        "adapters": {
            f: digest(HERE / f)
            for f in (
                "inference_transfer.py",
                "inference_score.py",
                "inference-sources.json",
                "check.py",
                "context_migration.py",
                "disconnected_trial.py",
            )
        },
        "population": "All 9832 GLUE validation_mismatched identifiers per language. Machine-translated Portuguese and English are dependent. MultiNLI family used to train the provider. No tuning or promotion.",
        "cases": N,
        "excluded": 0,
        "languages": ["pt", "en"],
        "labels": LABELS,
        "workers": JOBS,
        "policy": LIMITS,
        "total_seconds": 2400,
        "case_seconds": 240,
        "input": "Explicit verify_claim. Each hypothesis is a claim, paired with its own premise. No retrieval or extra context. Batches of 64 in file order. No retries on content errors. Failed batches remain missing.",
        "comparison": "Score every case. Constant neutral and normalized word containment per language. NLI winner, winner at score >= .98, paired agreement, agreement with both scores >= .98, and arithmetic mean. Pair only matching IDs with matching reference. Both languages cost at most two steps per case. Confidence is uncalibrated. Report coverage, precision, confusion, exclusive and shared errors.",
    }


def rows(labels=False):
    specs = read(SOURCES)
    result = {}
    for lang in ("en", "pt"):
        path = WORK / lang / specs[lang]["file"]
        if lang == "pt":
            raw = list(map(json.loads, path.read_bytes().splitlines()))
        else:
            code = """import json,sys,pyarrow,pyarrow.parquet as pq
assert pyarrow.__version__=='26.0.1'
x=pq.read_table(sys.argv[1],use_threads=False)
assert json.loads(x.schema.metadata[b'huggingface'])['info']['features']['label']['names']==['entailment','neutral','contradiction']
print(json.dumps(x.to_pylist()))"""
            raw = json.loads(
                subprocess.check_output([READER, "-B", "-c", code, path], timeout=45)
            )
        items = {}
        for rec in raw:
            idx = int(rec["idx"])
            require(idx not in items, "Duplicate ID")
            if labels:
                label = rec["label"]
                require(type(label) is int and label in range(3), "Label")
                items[idx] = LABELS[label]
            else:
                items[idx] = {"claim": rec["hypothesis"], "evidence": rec["premise"]}
        require(len(items) == N, "Population")
        result[lang] = items
    require(result["en"].keys() == result["pt"].keys(), "Unpaired IDs")
    return result


def tasks(data):
    for i in range(0, N, 64):
        for lang in ("pt", "en"):
            chunk = list(data[lang].items())[i : i + 64]
            q = {
                "inputs": {"claim_pairs": [pair for _, pair in chunk]},
                "language": lang,
                "capabilities": ["verify_claim"],
                "policy": LIMITS,
            }
            yield f"{lang}-{i // 64:03d}", [idx for idx, _ in chunk], q


def validate_batch(row, key, ids, q):
    require(
        row["key"] == key and row["ids"] == ids and row["request"] == seal(q),
        "Request binding",
    )
    require(0 < row["ms"] <= LIMITS["max_seconds"] * 1000 + 5000, "Deadline")
    if row["error"]:
        require(
            not row["predictions"] and row["error"] in ("token_limit", "input_limit"),
            "Unexpected refusal",
        )
        return
    require(
        row["loads"] == 1
        and row["steps"] == len(ids)
        and 0 < row["rss_kib"] <= LIMITS["max_mib"] * 1024,
        "Budget",
    )
    require(len(row["predictions"]) == len(ids), "Coverage")
    for j, item in enumerate(row["predictions"]):
        require(item["index"] == j, "Order")
        validate("verify_claim", item)


async def predict(batch, worker):
    async with server() as (session, version):
        require(version == PROTOCOL, "Protocol")
        for seq, (key, ids, q) in enumerate(batch):
            path = WORK / "responses" / (key + ".json")
            if path.exists():
                validate_batch(read(path), key, ids, q)
                continue
            start = time.monotonic()
            out = await call(session, "analyze", {"request": q})
            ms = round(1000 * (time.monotonic() - start), 3)
            ex = out["execution"]
            require(
                ex["generative_calls"] == 0 and ex["steps_used"] <= 64, "Unplanned work"
            )
            error = out.get("error", {}).get("code")
            if error:
                require(
                    not out.get("result") and not out.get("operations"), "Partial batch"
                )
                predictions = []
            else:
                predictions = out["result"]["relations"]
                proof = out["evidence"]
                require(
                    out["status"] == "ok"
                    and len(proof) == 1
                    and out["result_evidence"] == {"verify": ["e0"]}
                    and proof[0]["id"] == "e0"
                    and proof[0]["location"] == {"pair_indices": list(range(len(ids)))}
                    and proof[0]["provenance"]["model"] == MODEL
                    and proof[0]["provenance"]["revision"] == REV
                    and proof[0]["value"] == out["result"]
                    and ex["steps"] == ["verify_claim"],
                    "Evidence",
                )
            row = {
                "key": key,
                "ids": ids,
                "request": seal(q),
                "predictions": predictions,
                "error": error,
                "ms": ms,
                "steps": ex["steps_used"],
                "rss_kib": ex["peak_tree_rss_kib"],
                "loads": ex["models_loaded"],
                "worker": worker,
                "sequence": seq,
            }
            validate_batch(row, key, ids, q)
            save(path, row)
            if seq % 10 == 0:
                print(worker, seq, ms, flush=True)


def process(args):
    worker, batch = args
    models = (root() / "models").resolve()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        (Path(tmp) / "models").symlink_to(models, target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=tmp):
            require(fingerprint() == read(PLAN)["engine"], "Environment")
            asyncio.run(predict(batch, worker))


def receipt():
    hashes = {p.stem: digest(p) for p in (WORK / "responses").glob("*.json")}
    require(len(hashes) == 2 * ((N + 63) // 64), "Missing batch")
    return {"plan": digest(PLAN), "receipts": hashes}


def collect():
    start = time.monotonic()
    require(plan() == read(PLAN), "Changed trial")
    jobs = list(tasks(rows()))
    (WORK / "responses").mkdir(mode=0o700, exist_ok=True)
    require(not (WORK / "sealed.json").exists(), "Already sealed")
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(process, [(i, jobs[i::JOBS]) for i in range(JOBS)]))
    require(time.monotonic() - start <= read(PLAN)["total_seconds"], "Total time")
    save(WORK / "sealed.json", receipt())


if __name__ == "__main__":
    with (WORK / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(PLAN, plan())
        elif sys.argv[1:] == ["predict"]:
            collect()
        else:
            raise ValueError("Expected plan or predict")
