"""Blind, offline SNLI validation with a reversed pair and displaced-premise control."""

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

import inference_transfer as trial
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from inference_transfer import LABELS, LIMITS, MODEL, REV, read, save
from textscan_check import NETWORK

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

N = 10000
WORK = trial.BASE / "snli-direction"
PLAN = HERE / "direction-plan.json"
SOURCE = HERE / "direction-sources.json"
VERSION = HERE / "results/source-pairlimit.json"
ARCHIVE = trial.BASE / "pairlimit/1/dist" / trial.WHEEL
ARMS = ("forward", "reverse", "displaced")
JOBS = 4


def plan():
    verify()
    wheel = read(VERSION)["wheel"]
    require(
        network() == NETWORK and check_install(ARCHIVE, wheel) == 56,
        "Installed package",
    )
    spec = read(SOURCE)
    src = WORK / "en" / spec["file"]
    require(
        digest(src) == spec["sha256"]
        and src.stat().st_size == spec["bytes"]
        and digest(WORK / "en/README.md") == spec["card_sha256"],
        "Source identity",
    )
    model = verify_artifacts(MODEL)
    require(model["status"] == "ok" and model["revision"] == REV, "Provider")
    return {
        "protocol": LOCK,
        "transport": trial.PROTOCOL,
        "installed": wheel,
        "engine": fingerprint(),
        "provider": MODEL,
        "revision": REV,
        "manifest": digest(root() / "models" / MODEL / "manifest.json"),
        "network": network(),
        "python": sys.version.split()[0],
        "reader": "pyarrow 26.0.1",
        "adapters": {
            str(p.relative_to(HERE.parent)): digest(p)
            for p in (
                SOURCE,
                VERSION,
                Path(__file__).resolve(),
                HERE / "inference_transfer.py",
                HERE / "inference_score.py",
                HERE / "check.py",
                HERE / "context_migration.py",
                HERE / "disconnected_trial.py",
                HERE.parent / "examples/contradiction_review.py",
                HERE.parent / "examples/paired_claims.py",
            )
        },
        "cases": N,
        "languages": ["en"],
        "labels": LABELS,
        "workers": JOBS,
        "policy": LIMITS,
        "arms": list(ARMS),
        "total_seconds": 2400,
        "population": "SNLI validation, every row in source order. Process all 10000 without labels. Exclude only label -1 from quality metrics after sealing, count all expenditure and report missing. Cluster by exact original premise.",
        "inputs": "Forward premise to hypothesis. Reverse swaps the two. Displaced uses same hypothesis with a different premise at +5000 modulo 10000, advance to next distinct if necessary. No new gold for swapped inputs. No content retries.",
        "comparison": "Three-way forward, neutral constant, word containment and forward winner at .98. Separately flag contradictions only. Compare forward .98 to forward and reverse .98, and forward .98 vetoed if displaced also flags contradiction at .98. All decisions use at most two steps per case. Report precision, coverage, recall and counts, matched-volume forward ranked by contradiction score descending then source row ascending. Compare counts of unique correct and wrong alerts. Loss = 10 per wrong alert plus 1 per missed actual contradiction.",
        "control": "Report retention of the forward strong label at .98 on displaced text per class. Not an accuracy estimate or proof of error.",
        "consumer": "Fresh forward pass, reverse only .98 contradiction candidates. Require identical flags to dense bidirectional rule on all rows, never use displaced input for live review. No tuning, independent verifier claim or promotion.",
    }


def rows(labels=False):
    if labels:
        require(receipt() == read(WORK / "sealed.json"), "Predictions changed")
    path = WORK / "en" / read(SOURCE)["file"]
    code = """import json,sys,pyarrow,pyarrow.parquet as pq
assert pyarrow.__version__=='26.0.1'
cols=['label'] if sys.argv[2]=='labels' else ['premise','hypothesis']
x=pq.read_table(sys.argv[1],columns=cols,use_threads=False)
assert json.loads(x.schema.metadata[b'huggingface'])['info']['features']['label']['names']==['entailment','neutral','contradiction']
print(json.dumps(x.to_pylist()))"""
    values = json.loads(
        subprocess.check_output(
            [trial.READER, "-B", "-c", code, path, "labels" if labels else "text"],
            timeout=45,
        )
    )
    require(len(values) == N, "Population")
    if labels:
        require(
            all(
                type(r["label"]) is int and r["label"] in (-1, 0, 1, 2) for r in values
            ),
            "Label",
        )
        return [None if r["label"] == -1 else LABELS[r["label"]] for r in values]
    return [{"claim": r["hypothesis"], "evidence": r["premise"]} for r in values]


def tasks(data):
    for i in range(0, N, 64):
        ids = list(range(i, min(N, i + 64)))
        groups = {name: [] for name in ARMS}
        for idx in ids:
            pair = data[idx]
            groups["forward"].append(pair)
            groups["reverse"].append(
                {"evidence": pair["claim"], "claim": pair["evidence"]}
            )
            offset = (idx + N // 2) % N
            while data[offset]["evidence"] == pair["evidence"]:
                offset = (offset + 1) % N
                require(offset != idx, "No distinct premise")
            groups["displaced"].append(pair | {"evidence": data[offset]["evidence"]})
        for name, pairs in groups.items():
            yield (
                f"{name}-{i // 64:03d}",
                ids,
                {
                    "inputs": {"claim_pairs": pairs},
                    "language": "en",
                    "capabilities": ["verify_claim"],
                    "policy": LIMITS,
                },
            )


def process(args):
    worker, batch = args
    models = (root() / "models").resolve()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        (Path(tmp) / "models").symlink_to(models, target_is_directory=True)
        with (
            patch.dict(os.environ, MODEL_POOL_HOME=tmp),
            patch.object(trial, "WORK", WORK),
        ):
            require(fingerprint() == read(PLAN)["engine"], "Environment")
            asyncio.run(trial.predict(batch, worker))


def receipt():
    hashes = {p.stem: digest(p) for p in (WORK / "responses").glob("*.json")}
    require(len(hashes) == len(ARMS) * ((N + 63) // 64), "Missing batch")
    return {"plan": digest(PLAN), "receipts": hashes, "seal": seal(hashes)}


def collect():
    start = time.monotonic()
    require(plan() == read(PLAN), "Changed trial")
    jobs = list(tasks(rows()))
    (WORK / "responses").mkdir(mode=0o700, exist_ok=True)
    require(not (WORK / "sealed.json").exists(), "Already sealed")
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(process, [(i, jobs[i::JOBS]) for i in range(JOBS)]))
    require(time.monotonic() - start <= read(PLAN)["total_seconds"], "Deadline")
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
