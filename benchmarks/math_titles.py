"""Freeze a transfer test of protected slots before encoding any Mathematica title."""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
import title_vectors as base
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = base.ROOT.parent / "cqa-mathematica"
WORK = ROOT / "vectors"
PLAN = HERE / "math-titles-plan.json"
FILES = {
    "corpus/mathematica/corpus/corpus-00000-of-00001.parquet": "6442de2833baf2ec332b0ca9120ca5bf98a9a7bf7b8c4ad357a8b3eac1f69bca",
    "corpus/mathematica/queries/queries-00000-of-00001.parquet": "78ca3ee7dea6097a5472643292576fc86e4671e2dd3976bacc9ae2c72bd0af40",
}
EVENTS = ROOT / "events"


def inventory():
    network()
    require(all(digest(ROOT / k) == v for k, v in FILES.items()), "Inputs")
    data = json.loads(
        subprocess.check_output(
            [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / "math_titles_read.py"],
            timeout=60,
        )
    )
    require(data["version"] == "26.0.1", "Reader")
    parts = {}
    for key, role, n in (("corpus", "passage", 16705), ("queries", "query", 804)):
        rows = sorted(data[key], key=lambda x: seal(x[0]))
        parts[role] = {i: s.strip() for i, s in rows}
        require(
            len(parts[role]) == len(rows) == n
            and all(0 < len(t) <= 150 for t in parts[role].values()),
            "Inventory",
        )
    require(parts["query"].keys().isdisjoint(parts["passage"]), "IDs")
    return parts


def plan(parts):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "math-titles", "Consumer")
    delivery = HERE / "results/delivery-dispatchclock.json"
    wheel = ROOT.parent / "rebuilt-dispatchclock/model_pool_mcp-0.5.1-py3-none-any.whl"
    check_install(wheel, read(delivery)["archive"])
    with base.bitext.store(base.NAMES):
        for name in base.NAMES:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == base.bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "engine": engine,
        "archive": digest(wheel),
        "delivery": digest(delivery),
        "models": {k: base.bitext.PINS[k] for k in base.NAMES},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "math_titles.py",
                "math_titles_read.py",
                "title_vectors.py",
                "context_migration.py",
                "check.py",
                "disconnected_trial.py",
                "bitext.py",
                "cqa_trial.py",
                "entity_validation.py",
                "squad_context.py",
                "horizon_trial.py",
                "retrieval_diagnostic.py",
                "observation/sitecustomize.py",
            )
        },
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
        "source": "BEIR CQADupStack Mathematica, Hoogeveen, Verspoor and Baldwin. Cards CC BY-SA 4.0, Stack Exchange contributions licensed by revision. Private evaluation.",
        "revisions": base.REVISIONS,
        "files": FILES,
        "card": digest(ROOT / "corpus/README.md"),
        "access": digest(ROOT / "ACCESS.md"),
        "judgments": {
            "path": "mathematica/test.tsv",
            "bytes": 19779,
            "blob": "cd734d74f85dd6cfc7bf7778c7f13e524cd0a208",
        },
        "partition": seal(list(base.batches(parts))),
        "ids": {k: seal(list(v)) for k, v in parts.items()},
        "sizes": {k: len(v) for k, v in parts.items()},
        "jobs": base.JOBS,
        "policy": base.POLICY,
        "prompts": base.PROMPTS,
        "execution": "MCP preview and analyze each batch of up to 16. Force each encoder by exclusion. First and last of each role/provider also via CLI and PT/EN ask. No retries. Seal ranking code before ranking and all ranks before obtaining judgments.",
        "budget": "One shared build including both query matrices, audit and parity up to 3600 s wall. 7 concurrent single-thread CPU requests. 1200 s for all 804 searches and fusion. Charge full build and search to every case, report amortized figures separately.",
        "ranking": "English, titles only. Top 16 BM25 positive hits and 16 per encoder by cosine. Stable order by seal of ID. Equal weights, reciprocal rank fusion k=60. Protect floor(8/n) from each list then fill from fusion. All pairs and triple, with and without protection. MCP fusion for both triple variants.",
        "primary": "Hit at eight on every query. Require protected triple to beat unprotected triple and every single method with positive paired lower 95% bound for each. 2000 bootstrap draws seed 20261218 over components linked by shared positive judgments. Human review only.",
        "secondary": "Hit at one and sixteen for ordinary lists. Leave one out, exclusive gains and losses. If BM25 and E5 top eight sets agree at full length, use protected pair else protected triple. Simulated only, charge all computations. Same family as Android and English, no qualification.",
    }


def observe(path):
    return patch.dict(
        os.environ,
        MODEL_POOL_TEST_EVENTS=str(path),
        PYTHONPATH=str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
    )


def execute(items):
    with patch.object(base, "WORK", WORK), observe(EVENTS):
        base.execute(items)


def run(action):
    start = time.monotonic()
    parts = inventory()
    pin = plan(parts)
    if action == "pin":
        save(PLAN, pin)
        return
    require(
        action == "run"
        and read(PLAN) == pin
        and not EVENTS.exists()
        and not (ROOT / "qrels").exists(),
        "Plan",
    )
    items = list(enumerate(base.batches(parts)))
    WORK.mkdir(mode=0o700)
    with ProcessPoolExecutor(max_workers=base.JOBS) as pool:
        list(pool.map(execute, [items[i :: base.JOBS] for i in range(base.JOBS)]))
    require(plan(inventory()) == pin, "Final drift")
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    elapsed = time.monotonic() - start
    require(elapsed <= base.SHARED_SECONDS, "Build deadline")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "hashes": hashes,
            "seconds": elapsed,
            "events": digest(EVENTS),
        },
    )


if __name__ == "__main__":
    run(sys.argv[1])
