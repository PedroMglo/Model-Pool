"""Separate builds for single-encoder and lexical-plus-encoder HINT3 paths."""

import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
from unittest.mock import patch

import bitext
import title_rank
import title_vectors as vectors
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/hint3"
PLAN = HERE / "hint-vectors-plan.json"
SIZES = {"curekart": (599, 991), "powerplay11": (471, 983), "sofmattress": (328, 397)}
FILES = {
    "LICENSE.md": "a5df081ff80f725f7bcada010abb9fc76ccb72afe7416c7a2665af022b300940",
    "curekart_test.csv": "47bf651cafa8b8f476ca4bea3052ee9a29c5bc6a4d841f2162f12ad16064f5a0",
    "powerplay11_test.csv": "a2d5d03202e8ca116444162560647d0a7633c622fa782c09fe5cb7e196d462a9",
    "sofmattress_test.csv": "9c4746f7cf445b5db276260e1c05b9e7b102fa2bca0ce1ace20f51df0ba53aae",
    "curekart_train.csv": "99620b357d20801cbbebe2823d606d1afecd9414074d97a7386aaf2493f8911f",
    "powerplay11_train.csv": "16847d06e62244ef902fe62a61261e8daec61d14335e535fcddf1752a8c8449b",
    "sofmattress_train.csv": "0addf4dc4b9df1e71509da5318d5a9f6e9a5d6eb98b9584d55cab3da7badf4b1",
}
ARMS = ["single", "team"]
JOBS = 5
MODEL = "e5-small"
original_batches = vectors.batches


def column(service, role, field):
    require(role in ("passage", "query") and field in ("sentence", "label"), "Column")
    split = "train" if role == "passage" else "test"
    key = f"{service}_{split}.csv"
    require(digest(ROOT / key) == FILES[key], "Input")
    with (ROOT / key).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        extra = key == "powerplay11_train.csv"
        require(
            next(reader) == ["sentence", "label"] + ([""] if extra else []), "Header"
        )
        data = {}
        for i, row in enumerate(reader):
            value = row[int(field == "label")].strip()
            require(len(row) == 2 + int(extra) and value, "Row")
            data[f"{service}/{role}/{i}"] = value
    require(len(data) == SIZES[service][int(role == "query")], "Length")
    return {i: data[i] for i in sorted(data, key=seal)}


def inventory():
    network()
    verify()
    require(digest(ROOT / "LICENSE.md") == FILES["LICENSE.md"], "Terms")
    return {
        s: {r: column(s, r, "sentence") for r in ("passage", "query")} for s in SIZES
    }


def batches(parts):
    return chain.from_iterable(original_batches(v) for v in parts.values())


def plan(parts):
    require(os.environ["MODEL_POOL_CONSUMER"] == "hint-review", "Consumer")
    with bitext.store([MODEL]):
        check = verify_artifacts(MODEL)
        require(
            check["status"] == "ok" and check["revision"] == bitext.PINS[MODEL], "Model"
        )
        engine = fingerprint()
    with patch.object(vectors, "NAMES", [MODEL]):
        jobs = list(batches(parts))
    return {
        "protocol": LOCK,
        "engine": engine,
        "model": bitext.PINS[MODEL],
        "provider": MODEL,
        "network": network(),
        "delivery": digest(HERE / "results/delivery-rankreply.json"),
        "prior": digest(HERE / "results/open-transfer.json"),
        "files": FILES,
        "revision": "99965c892ea9a6801a87083d3861b0b04c91a4e7",
        "source": "Arora et al., HINT3 v2, hellohaptik/HINT3, ODbL 1.0 and DbCL 1.0. Private research. Ignore optional author notes. No chat actions.",
        "hardware": seal(
            [
                next(s for s in open("/proc/cpuinfo") if s.startswith("model name")),
                open("/proc/meminfo").readline(),
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "hint_vectors.py",
                "title_vectors.py",
                "title_rank.py",
                "bitext.py",
                "check.py",
                "disconnected_trial.py",
                "entity_validation.py",
                "squad_context.py",
                "horizon_trial.py",
                "faquad_score.py",
            )
        },
        "python": sys.version,
        "jobs": JOBS,
        "arms": ARMS,
        "sizes": {k: list(v) for k, v in SIZES.items()},
        "partition": seal(parts),
        "tasks": seal(jobs),
        "batches": len(jobs),
        "policy": vectors.POLICY,
        "prompts": vectors.PROMPTS,
        "execution": "Two fresh, sequential embeddings builds with the same E5 revision. Stable hash order, single-store E5 only, no research encoders. Both paths use MCP preview and analyze for every batch and PT/EN ask and CLI at endpoints in each service and role. No substitutions or retries. No test label for choices.",
        "budget": "Both arms each charged one full build up to 1800 seconds, and all search, voting and transport up to 600 seconds. Five single-thread requests concurrently. First batch per lane reported separately. Total ceiling per arm 2400s. Account service batch times separately. No speed claim from sequential runs.",
        "primary": "Compare installed MCP rank_fusion BM25 + E5 and E5 alone, each unanimous over eight examples. Keep all test rows. Require >=98% pooled precision and >=30% coverage on each service, positive paired 95% lower bounds on savings against E5 and BM25 at error price 10 with omission cost 1, plus same result on queries disjoint from training. No automatic promotion.",
        "secondary": "Compare a limited-support rule requiring both rankings to agree on all examples up to eight, with at least three distinct uncontested examples. Report label scarcity, exact overlaps, refusals, coverage, loss at 1,10,50 and resource costs. Same test services are one study. Pin evaluator before ranking.",
    }


def lane(work, tasks):
    with patch.multiple(vectors, WORK=work, NAMES=[MODEL], JOBS=JOBS):
        vectors.execute(tasks)


def audit(parts, arm):
    with patch.multiple(
        vectors, WORK=ROOT / arm, PLAN=PLAN, NAMES=[MODEL], JOBS=JOBS, batches=batches
    ):
        return title_rank.audit_build(parts)


def main(action):
    parts = inventory()
    pin = plan(parts)
    if action == "pin":
        save(PLAN, pin)
        return
    require(action == "run" and pin == read(PLAN), "Plan")
    with patch.object(vectors, "NAMES", [MODEL]):
        tasks = list(enumerate(batches(parts)))
    for arm in ARMS:
        start = time.monotonic()
        work = ROOT / arm
        work.mkdir(mode=0o700)
        with ProcessPoolExecutor(max_workers=JOBS) as pool:
            list(pool.map(lane, [work] * JOBS, [tasks[i::JOBS] for i in range(JOBS)]))
        require(plan(inventory()) == pin, "Drift")
        hashes = [digest(work / f"{i}.json") for i, _ in tasks]
        elapsed = time.monotonic() - start
        require(elapsed <= 1800, "Budget")
        save(
            work / "seal", {"plan": digest(PLAN), "hashes": hashes, "seconds": elapsed}
        )


if __name__ == "__main__":
    main(sys.argv[1])
