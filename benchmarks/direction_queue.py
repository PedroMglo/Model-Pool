"""Second-pass packing experiment, independent of all reference labels."""

import asyncio
import fcntl
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, call, digest, require, server
from direction_replay import manifest
from direction_score import cost, dense, is_flag
from direction_trial import (
    JOBS,
    LIMITS,
    MODEL,
    PLAN,
    REV,
    WORK,
    N,
    plan,
    read,
    receipt,
    rows,
    save,
    tasks,
    trial,
)

from examples.queued_contradictions import queued_review
from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

OUT = WORK / "queued"
DESIGN = HERE / "direction-queue-plan.json"


def design():
    require(plan() == read(PLAN), "Plan changed")
    return {
        "original": digest(PLAN),
        "sources": {
            str(p.relative_to(HERE.parent)): digest(p)
            for p in (
                Path(__file__).resolve(),
                HERE / "direction_replay.py",
                HERE / "direction_score.py",
                HERE.parent / "examples/queued_contradictions.py",
                HERE.parent / "examples/claim_intake.py",
            )
        },
        "scope": "Supplementary cost comparison, no labels. Four independent jobs in identical shard order to the live review. Same provider, limits and thresholds. Fresh calls. Group second readings across batches inside each job, preserving row order. Require equality of every score and flag. Report requests, loads, steps, maximum per-request RSS and summed wall time. No promotion or latency guarantee.",
    }


def assignments(data):
    groups = [ids for k, ids, _ in tasks(data) if k.startswith("forward-")]
    return [[i for ids in groups[j::JOBS] for i in ids] for j in range(JOBS)]


async def consume(worker, items):
    calls = []
    async with server() as (session, version):
        require(version == trial.PROTOCOL, "MCP")

        async def analyze(q):
            started = time.monotonic()
            result = await call(session, "analyze", {"request": q})
            elapsed = round((time.monotonic() - started) * 1000, 3)
            ex = result["execution"]
            source = result["evidence"][0]["provenance"]
            require(
                ex["models_loaded"] == 1
                and ex["generative_calls"] == 0
                and ex["steps"] == ["verify_claim"]
                and source["model"] == MODEL
                and source["revision"] == REV,
                "Unexpected execution",
            )
            calls.append(
                {
                    "request": seal(q),
                    "steps": ex["steps_used"],
                    "loads": ex["models_loaded"],
                    "rss_kib": ex["peak_tree_rss_kib"],
                    "ms": elapsed,
                    "predictions": result["result"]["relations"],
                }
            )
            return result

        flags = await queued_review(analyze, items)
    save(OUT / f"{worker}.json", {"calls": calls, "flags": flags})


def process(args):
    j, items = args
    models = (root() / "models").resolve()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        (Path(tmp) / "models").symlink_to(models, target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=tmp):
            require(fingerprint() == read(PLAN)["engine"], "Environment")
            asyncio.run(consume(j, items))


def receipts():
    return {
        "plan": digest(DESIGN),
        "runs": [digest(OUT / f"{j}.json") for j in range(JOBS)],
    }


def verify_trials():
    require(
        design() == read(DESIGN)
        and receipt() == read(WORK / "sealed.json")
        and manifest() == read(WORK / "review-seal.json"),
        "Input seals",
    )


def run():
    verify_trials()
    start = time.monotonic()
    data = rows()
    OUT.mkdir(mode=0o700)
    groups = assignments(data)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                process, [(j, [data[i] for i in ids]) for j, ids in enumerate(groups)]
            )
        )
    require(time.monotonic() - start <= read(PLAN)["total_seconds"], "Deadline")
    save(WORK / "queue-seal.json", receipts())


def report():
    verify_trials()
    require(receipts() == read(WORK / "queue-seal.json"), "Changed queue")
    data = rows()
    predictions, _ = dense(data)
    all_calls = []
    sparse = []
    full_flags = {}
    for key, ids, _ in tasks(data):
        if key.startswith("forward-"):
            r = read(WORK / "review" / (key + ".json"))
            sparse.extend(r["calls"])
            full_flags.update(zip(ids, r["flags"], strict=True))
    for j, indices in enumerate(assignments(data)):
        row = read(OUT / f"{j}.json")
        strong = [i for i in indices if is_flag(predictions["forward"][i])]
        require(
            seal(row["flags"]) == seal([full_flags[i] for i in indices]),
            "Changed flags",
        )
        calls = iter(row["calls"])
        for arm, positions in (("forward", indices), ("reverse", strong)):
            for start in range(0, len(positions), 64):
                group = positions[start : start + 64]
                batch = [data[i] for i in group]
                if arm == "reverse":
                    batch = [
                        {"claim": p["evidence"], "evidence": p["claim"]} for p in batch
                    ]
                q = {
                    "language": "en",
                    "capabilities": ["verify_claim"],
                    "inputs": {"claim_pairs": batch},
                    "policy": LIMITS | {"max_steps": len(group)},
                }
                rec = next(calls)
                require(
                    rec["request"] == seal(q)
                    and rec["steps"] == len(group)
                    and rec["loads"] == 1
                    and 0 < rec["ms"] <= 95000
                    and 0 < rec["rss_kib"] <= 3072 * 1024,
                    "Wrong request or budget",
                )
                expected = [
                    predictions[arm][i] | {"index": k} for k, i in enumerate(group)
                ]
                require(seal(rec["predictions"]) == seal(expected), "Changed scores")
                all_calls.append(rec)
        require(next(calls, None) is None, "Extra calls")
    require(
        len(full_flags) == N
        and cost(all_calls)["comparisons"] == cost(sparse)["comparisons"],
        "Coverage",
    )
    return {
        "plan": digest(DESIGN),
        "sealed": digest(WORK / "queue-seal.json"),
        "original": digest(WORK / "review-seal.json"),
        "immediate": cost(sparse),
        "grouped": cost(all_calls),
        "identical_flags": N,
        "alerts": sum(full_flags.values()),
    }


if __name__ == "__main__":
    with (WORK / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(DESIGN, design())
        elif sys.argv[1:] == ["run"]:
            run()
        elif sys.argv[1:] == ["report"]:
            print(json.dumps(report(), indent=2, sort_keys=True))
        else:
            raise ValueError("Expected plan, run or report")
