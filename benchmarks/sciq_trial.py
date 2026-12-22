"""Fixed common shortlists and real per-model controls on SciQ validation."""

import asyncio
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import bitext
import faquad
import global_trial
import passage_trial as trial
import peer_passages
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save
from passage_trial import A, B
from squad_context import read

from examples.index_review import ReviewIndex, confirm
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/sciq"
SOURCE = ROOT / "data/validation-00000-of-00001.parquet"
WORK = ROOT / "predictions"
PLAN = HERE / "sciq-plan.json"
JOBS = 4
REVISION = "2c94ad3e1aafab77146f384e23536f97a4849815"
SHA = "455dd9f1d725cd3ecbce369799a2fbbdbbfecf51ab84a86d56ba3370dc847b8a"


def source():

    require(
        digest(SOURCE) == SHA
        and digest(ROOT / "README.md")
        == "f16f71b220a0e205672f6f0c8afb40e37f7a158541f759593745fe52162f8ad8",
        "SciQ source",
    )
    reader = ROOT.parent / "Q05/reader/bin/python"
    data = json.loads(
        subprocess.run(
            [reader, "-I", HERE / "sciq_read.py"],
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout
    )
    require(data["version"] == "26.0.1", "Reader version")
    return [v.strip() for v in data["question"]], [v.strip() for v in data["support"]]


def tasks():
    questions, texts = source()
    pool = sorted(set(texts) - {""}, key=seal)
    require(
        len(questions) == len(set(questions)) == 1000
        and len(pool) == 887
        and texts.count("") == 113,
        "Inventory",
    )
    by_key = {seal(q): q for q in questions}
    index = ReviewIndex(pool)
    items = []
    for key, q in sorted(by_key.items()):
        batch, top = index.candidates(q)
        require(len(batch) == 8, "Candidate count")
        order = sorted(batch, key=lambda i: seal([key, pool[i]]))
        inputs = {
            "query": q,
            "passages": [pool[i] for i in order],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        require(q not in inputs["passages"], "Unexpected literal")
        items.append((key, inputs, order.index(top) if top is not None else None))
    return items


def plan(items):

    verify()
    parent = read(global_trial.PLAN)
    identity = global_trial.plan(items)
    require(
        identity["hardware"] == parent["hardware"]
        and identity["engine"] == parent["engine"],
        "Installation",
    )
    return {
        "protocol": LOCK,
        "isolation": network(),
        "engine": identity["engine"],
        "hardware": identity["hardware"],
        "models": identity["models"],
        "policy": trial.POLICY,
        "case_seconds": 1200,
        "jobs": JOBS,
        "arms": trial.ARMS,
        "prompts": trial.routes.PROMPTS,
        "pyarrow": "26.0.1",
        "source": f"https://huggingface.co/datasets/allenai/sciq/tree/{REVISION}",
        "revision": REVISION,
        "license": "SciQ by Welbl, Liu and Gardner. CC BY-NC 3.0. Local noncommercial research only.",
        "file": SOURCE.name,
        "sha256": SHA,
        "card": digest(ROOT / "README.md"),
        "previous": digest(global_trial.PLAN),
        "development": digest(HERE / "results/global.json"),
        "helpers": {
            **identity["helpers"],
            **{
                k: digest(HERE.parent / k)
                for k in (
                    "examples/index_review.py",
                    "benchmarks/sciq_trial.py",
                    "benchmarks/sciq_score.py",
                    "benchmarks/sciq_read.py",
                    "benchmarks/title_retrieval_score.py",
                    "benchmarks/faquad.py",
                )
            },
        },
        "partition": seal(items),
        "n": len(items),
        "known": 887,
        "selection": "All 1000 validation questions. One common list of eight BM25 candidates across 887 distinct nonempty validation supports. Passage hash tie order. Withhold on tied global winners. Shuffle by question and passage hashes. No choices, answer, row position or label supplied.",
        "execution": "Four isolated stdio stores. Discovery then preview and analyze for each rotated arm on every question. Diagnostic ask PT and EN and CLI on the adaptive path. No retries. Include shared preparation conservatively in every case budget. Charge all measured models. Separate first cases from subsequent ones.",
        "primary": "Compare global confirmation and local confirmation of E5 on the same primary-only ballot. Require precision >=0.98, higher coverage and strictly positive lower paired savings on 887 designated sources. Loss ten for a wrong source and one for omission. A missing shortlist hit is an error when proposed. Pair by distinct reference support.",
        "secondary": "Compare native, both individual model rankings, both model and lexical fusions, model pair, complete and adaptive votes, MiniLM confirmation and always abstain. Costs at 1 and 50. Report unknown outcomes and precision bounds on all 1000. No automatic decision or promotion.",
        "scope": "Supplemental joint retrieval study, not multiple-choice accuracy. English science questions. PT and EN refer to the instruction. All policies are for human review.",
    }


def suggestions(replies, leader):
    votes = replies["primary"]["votes"]
    base = peer_passages.choices(replies["adaptive"])
    return {
        **base,
        "index": leader,
        "confirmed": confirm(votes, leader, primary=A),
        "local": peer_passages.preferred_source(votes, A, peers=["bm25"]),
        "reviewer_confirmed": confirm(replies["secondary"]["votes"], leader, primary=B),
    }


async def shard(items, pin, preparation):
    with bitext.store(bitext.ENCODERS) as home:
        require(fingerprint() == pin["engine"], "Engine")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                "Discovery",
            )
            for i, (key, x, leader) in items:
                t = time.monotonic()
                arms = list(trial.ARMS)
                # Balance all four orders within each worker.
                split = (i // JOBS + i % JOBS) % len(arms)
                replies = {}
                for arm in arms[split:] + arms[:split]:
                    replies[arm] = await trial.predict(session, home, "eng", x, arm)
                guesses = suggestions(replies, leader)
                checks = await faquad.parity(session, home, x, replies["adaptive"])
                elapsed = time.monotonic() - t
                require(elapsed + preparation <= pin["case_seconds"], "Deadline")
                save(
                    WORK / f"{i:04}.json",
                    {
                        "key": key,
                        "input": seal(x),
                        "replies": replies,
                        "suggestions": guesses,
                        "checks": checks,
                        "seconds": elapsed,
                    },
                )


def worker(*args):
    asyncio.run(shard(*args))


def run():
    t = time.monotonic()
    items = tasks()
    pin = plan(items)
    require(pin == read(PLAN), "Plan drift")
    WORK.mkdir()
    preparation = time.monotonic() - t
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        jobs = [
            pool.submit(worker, list(enumerate(items))[j::JOBS], pin, preparation)
            for j in range(JOBS)
        ]
        for job in jobs:
            job.result()
    wall = time.monotonic() - start
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == len(items) and pin == plan(items), "Incomplete")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "files": files,
            "wall": wall,
            "preparation": preparation,
        },
    )
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan(tasks()))
        print(digest(PLAN))
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
