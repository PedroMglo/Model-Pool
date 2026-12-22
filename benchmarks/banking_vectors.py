"""One private embedding build for held-out example search. No task labels in requests."""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import title_rank as ranking
import title_vectors as vectors
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/banking77"
WORK = ROOT / "vectors"
PLAN = HERE / "banking-vectors-plan.json"
FILES = {
    "data/train-00000-of-00001.parquet": "8dc89b87a188509c42cce5a086e8f7c1ff4a225bdd9ae3f23e6cdfa5806e363a",
    "data/test-00000-of-00001.parquet": "1f40f777c33f0edfa6c530ff84fe2878db6490838c12d22d036f626948905341",
    "README.md": "f3786a5327fd6533c7c0ff3ff654e20ee3d1261d2fa41667381f59a2e42364e1",
}
SIZES = {"train": 10003, "test": 3080}


def column(split, field):
    path = f"data/{split}-00000-of-00001.parquet"
    require(digest(ROOT / "in" / path) == FILES[path], "Input drift")
    version, values = json.loads(
        subprocess.check_output(
            [
                ROOT.parent / "Q05/reader/bin/python",
                "-I",
                HERE / "banking_read.py",
                split,
                field,
            ],
            timeout=60,
        )
    )
    require(version == "26.0.1" and len(values) == SIZES[split], "Column")
    rows = {f"{split}-{i}": x for i, x in enumerate(values)}
    return {i: rows[i] for i in sorted(rows, key=seal)}


def normalize(text):
    return " ".join(text.casefold().split())


def inventory():
    network()
    require(digest(ROOT / "in/README.md") == FILES["README.md"], "Card")
    parts = {
        role: {i: t.strip() for i, t in column(split, "text").items()}
        for role, split in (("passage", "train"), ("query", "test"))
    }
    require(
        all(0 < len(t) <= 433 for rows in parts.values() for t in rows.values()),
        "Empty text",
    )
    return parts


def plan(parts):
    import numpy as np

    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "example-finder", "Consumer")
    with bitext.store(vectors.NAMES):
        for name in vectors.NAMES:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    documents = set(map(normalize, parts["passage"].values()))
    return {
        "protocol": LOCK,
        "engine": engine,
        "models": {k: bitext.PINS[k] for k in vectors.NAMES},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "banking_vectors.py",
                "banking_read.py",
                "title_vectors.py",
                "title_rank.py",
                "check.py",
                "disconnected_trial.py",
                "bitext.py",
                "cqa_trial.py",
                "entity_validation.py",
                "squad_context.py",
                "horizon_trial.py",
                "retrieval_diagnostic.py",
            )
        },
        "delivery": digest(HERE / "results/delivery-reserved.json"),
        "prior": digest(HERE / "results/title-losses.json"),
        "network": network(),
        "python": sys.version,
        "numpy": np.__version__,
        "pyarrow": "26.0.1",
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "source": "PolyAI/banking77. Casanueva et al., 2020. CC BY 4.0. English. Private local evaluation only.",
        "revision": "1846984189f2bc0ac51c6fc3a600fa9e1714e0c6",
        "files": FILES,
        "partition": seal(list(vectors.batches(parts))),
        "ids": {k: seal(list(v)) for k, v in parts.items()},
        "sizes": {k: len(v) for k, v in parts.items()},
        "overlap": sum(normalize(t) in documents for t in parts["query"].values()),
        "jobs": vectors.JOBS,
        "policy": vectors.POLICY,
        "prompts": vectors.PROMPTS,
        "execution": "Full official train as corpus and test as queries. MCP preview and analyze all batches, both models via exclusion. PT/EN diagnostic ask and CLI at first and last batch per role and provider. No retries. Text only. Train annotations used locally after ranks sealed. Test labels only after decisions sealed.",
        "budget": "One shared build up to 3600 s wall with 7 isolated single-thread CPU requests at once, ranking plus all decision rules up to 1200 s wall. Charge entire build and search to every case. Report amortized costs too.",
        "ranking": "Fix evaluator before ranking. Same word BM25, E5, MiniLM and all pairs and triple via RRF (60, 16 candidates per list). Stable order by hash of split and row position. Reserve two per provider for the eight-place review as in the Android diagnostic. No label sent to any model.",
        "primary": "Per-query hit at eight by same intent, reserved vs triple, BM25, E5 and MiniLM. Cluster paired bootstrap by intent. Require positive lower bounds against all four on full and without training overlaps. Report 1/8/16 and losses. No automatic qualification from retrieval.",
        "secondary": "Compare eight-neighbour voting and unanimity, three-list consensus, and selective escalation from BM25 to E5 to MiniLM on the existing rankings. Require distinct normalized examples before issuing unanimous proposals. Risks at error costs 1,10,50 vs withholding. Report coverage, precision and case overlap. No production changes.",
    }


def lane(items):
    with patch.object(vectors, "WORK", WORK):
        vectors.execute(items)


def audit(parts):
    with patch.multiple(vectors, WORK=WORK, PLAN=PLAN):
        return ranking.audit_build(parts)


def main(action):
    start = time.monotonic()
    parts = inventory()
    pin = plan(parts)
    if action == "pin":
        save(PLAN, pin)
        return
    require(action == "run" and read(PLAN) == pin, "Plan")
    items = list(enumerate(vectors.batches(parts)))
    WORK.mkdir(mode=0o700)
    workers = vectors.JOBS
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lane, [items[i::workers] for i in range(workers)]))
    require(plan(inventory()) == pin, "Final drift")
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    elapsed = time.monotonic() - start
    require(elapsed <= vectors.SHARED_SECONDS, "Deadline")
    save(WORK / "seal", {"plan": digest(PLAN), "hashes": hashes, "seconds": elapsed})


if __name__ == "__main__":
    main(sys.argv[1])
