"""Fresh isolated consumer run. Seal all outputs before joining them to dense predictions."""

import asyncio
import fcntl
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import call, digest, require, server
from direction_trial import (
    JOBS,
    MODEL,
    PLAN,
    REV,
    WORK,
    plan,
    read,
    receipt,
    rows,
    save,
    tasks,
    trial,
)

from examples.contradiction_review import review_contradictions
from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

OUT = WORK / "review"


async def consume(jobs):
    async with server() as (session, version):
        require(version == trial.PROTOCOL, "MCP protocol")
        for key, ids, q in jobs:
            target = OUT / (key + ".json")
            if target.exists():
                require(read(target)["ids"] == ids, "Wrong shard")
                continue
            calls = []

            async def analyze(request, calls=calls):
                started = time.monotonic()
                response = await call(session, "analyze", {"request": request})
                ms = round(1000 * (time.monotonic() - started), 3)
                ex = response["execution"]
                provenance = response["evidence"][0]["provenance"]
                count = len(request["inputs"]["claim_pairs"])
                require(
                    ex["steps_used"] == count
                    and ex["models_loaded"] == 1
                    and ex["generative_calls"] == 0
                    and ex["steps"] == ["verify_claim"]
                    and 0 < ms <= 95000
                    and 0 < ex["peak_tree_rss_kib"] <= 3072 * 1024
                    and provenance["model"] == MODEL
                    and provenance["revision"] == REV,
                    "Unexpected work or provider",
                )
                calls.append(
                    {
                        "request": seal(request),
                        "ms": ms,
                        "steps": count,
                        "rss_kib": ex["peak_tree_rss_kib"],
                        "loads": ex["models_loaded"],
                        "predictions": response["result"]["relations"],
                    }
                )
                return response

            flags = await review_contradictions(analyze, q["inputs"]["claim_pairs"])
            require(
                len(flags) == len(ids) and 1 <= len(calls) <= 2, "Incomplete response"
            )
            save(target, {"ids": ids, "calls": calls, "flags": flags})


def process(jobs):
    models = (root() / "models").resolve()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        (Path(tmp) / "models").symlink_to(models, target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=tmp):
            require(fingerprint() == read(PLAN)["engine"], "Environment")
            asyncio.run(consume(jobs))


def manifest():
    entries = {p.stem: digest(p) for p in OUT.glob("*.json")}
    return {
        "plan": digest(PLAN),
        "runner": digest(Path(__file__)),
        "receipts": entries,
        "seal": seal(entries),
    }


def run():
    start = time.monotonic()
    require(
        plan() == read(PLAN) and receipt() == read(WORK / "sealed.json"),
        "Dense trial identity",
    )
    require(not (WORK / "review-seal.json").exists(), "Already sealed")
    jobs = [t for t in tasks(rows()) if t[0].startswith("forward-")]
    OUT.mkdir(mode=0o700, exist_ok=True)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(process, [jobs[i::JOBS] for i in range(JOBS)]))
    require(time.monotonic() - start <= read(PLAN)["total_seconds"], "Deadline")
    result = manifest()
    require(set(result["receipts"]) == {k for k, _, _ in jobs}, "Review jobs")
    save(WORK / "review-seal.json", result)


if __name__ == "__main__":
    require(sys.argv[1:] == ["run"], "Expected run")
    with (WORK / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run()
