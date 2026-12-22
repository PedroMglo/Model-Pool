"""Measure confirmation by full-index evidence in a standalone MCP consumer."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import index_trial
import passage_trial as trial
import peer_passages as peers
import support_trial as prior
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import BASE, SHA, read

from examples.passage_index import PassageIndex
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

PLAN = HERE / "global-plan.json"
WORK = BASE / "global"
ARMS = ("words", "expanded")
JOBS = 3


def select(labels=False):
    require(digest(BASE / "dev.json") == SHA, "Source")
    rows = {}
    texts = set()
    for doc in read(BASE / "dev.json")["data"]:
        available = {}
        for p in doc["paragraphs"]:
            passage = p["context"].strip()
            texts.add(passage)
            for q in p["qas"]:
                available[seal(q["id"])] = (
                    (seal(doc["title"]), passage) if labels else q["question"].strip()
                )
        for key in sorted(available)[18:20]:
            rows[key] = available[key]
    require(len(rows) == 96 and len(texts) == 2067, "Population")
    return sorted(texts, key=seal), dict(sorted(rows.items()))


def tasks():
    pool, questions = select()
    by_key = {k: {} for k in questions}
    for arm in ARMS:
        index = PassageIndex(pool, expand=arm == "expanded")
        reverse = PassageIndex(pool[::-1], expand=arm == "expanded")
        for key, q in questions.items():
            batch = index.search(q)
            other = reverse.search(q, limit=1)
            require(len(batch) == 8 and other, "Short list")
            order = sorted(batch, key=lambda i: seal([key, pool[i]]))
            inputs = {
                "query": q,
                "passages": [pool[i] for i in order],
                "retrieval_mode": "cooperative",
                "retrieval_overflow": "pool",
            }
            require(q not in inputs["passages"], "Unexpected literal")
            unique = batch[0] == len(pool) - 1 - other[0]
            by_key[key][arm] = (inputs, order.index(batch[0]) if unique else None)
        del index, reverse
    return list(by_key.items())


def choices(output, leader):
    base = peers.choices(output)
    first = base["preferred"]
    return {
        **base,
        "index": leader,
        "confirmed": first if first == leader else None,
        "both": first if first == leader == base["preferred_lexical"] else None,
    }


def plan(items):
    verify()
    parent = json.loads(prior.PLAN.read_text())
    require(parent["policy"] == trial.POLICY, "Budget")
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = prior.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == parent["models"][name],
                "Weights",
            )
        require(fingerprint() == parent["engine"], "Engine")
    require(
        all(digest(HERE.parent / k) == v for k, v in parent["helpers"].items()),
        "Parent",
    )
    return {
        "protocol": LOCK,
        "isolation": network(),
        **{
            k: parent[k]
            for k in (
                "engine",
                "models",
                "source",
                "license",
                "sha256",
                "policy",
                "case_seconds",
            )
        },
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
                sys.version,
            ]
        ),
        "partition": seal(items),
        "n": len(items),
        "jobs": JOBS,
        "arms": list(ARMS),
        "helpers": {
            **parent["helpers"],
            **{
                k: digest(HERE.parent / k)
                for k in (
                    "examples/passage_index.py",
                    "benchmarks/global_trial.py",
                    "benchmarks/faquad_score.py",
                    "benchmarks/index_trial.py",
                )
            },
        },
        "previous": digest(prior.PLAN),
        "index": digest(index_trial.PLAN),
        "development": {
            k: digest(HERE / f"results/{k}.json") for k in ("support", "index-trial")
        },
        "selection": "SQuAD dev ID hashes 19 and 20 per article. Eight passages each, stable tie order by passage digest. Shuffle by question and passage digest. Withhold on index winner changes after reversing tie order.",
        "execution": "Alternate first arm by sorted query ID hash. Both arms preview and analyze the adaptive request via MCP stdio per question. Independent offline stores per shard. No retries. Verify votes, trace, model calls and caps.",
        "primary": "Compare E5 confirmed by the expanded global index with E5 confirmed by local BM25 on the word shortlist. Require at least 98% precision, higher coverage and positive lower paired savings per question at ten per wrong choice and one per abstention resampling articles.",
        "secondary": "Compare E5, index alone, confirmation by global, local, both, local or MiniLM, and adaptive voting on both lists. Track missing references, mistakes, abstentions, resources and loss at one and fifty. Full adaptive model costs charged per arm. Total index preparation measured separately from MCP execution.",
        "scope": "Joint diagnostic. New questions on previously used articles. No promotion or answer generation. Global and local lexical rankings share terms and are correlated.",
    }


async def shard(items, engine):
    with bitext.store(bitext.ENCODERS) as home:
        require(fingerprint() == engine, "Engine")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                "Discovery",
            )
            for i, (key, arms) in items:
                start = time.monotonic()
                results = {}
                for arm in ARMS if i % 2 == 0 else ARMS[::-1]:
                    inputs, leader = arms[arm]
                    t = time.monotonic()
                    obs = await trial.predict(session, home, "eng", inputs, "adaptive")
                    suggestions = choices(obs, leader)
                    results[arm] = {
                        "output": obs,
                        "seconds": time.monotonic() - t,
                        "suggestions": suggestions,
                        "input": seal(inputs),
                    }
                seconds = time.monotonic() - start
                require(seconds <= 1200, "Case time")
                save(
                    WORK / f"{i:02}.json",
                    {"key": key, "results": results, "seconds": seconds},
                )


def worker(*args):
    asyncio.run(shard(*args))


def run():
    t = time.monotonic()
    items = tasks()
    indexing = time.monotonic() - t
    pin = plan(items)
    require(pin == read(PLAN), "Plan drift")
    WORK.mkdir()
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        jobs = [
            pool.submit(worker, list(enumerate(items))[j::JOBS], pin["engine"])
            for j in range(JOBS)
        ]
        for job in jobs:
            job.result()
    wall = time.monotonic() - start
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == len(items) and plan(items) == pin, "Incomplete")
    save(
        WORK / "seal",
        {"plan": digest(PLAN), "files": files, "wall": wall, "indexing": indexing},
    )
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan(tasks()))
        print(digest(PLAN))
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
