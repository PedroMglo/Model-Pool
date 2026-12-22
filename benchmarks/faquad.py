"""Blind paragraph retrieval in Portuguese using the unchanged peer review consumer."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import passage_trial as trial
import peer_passages as peers
import route_matrix as routes
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

REVISION = "6ad978f20672bb41625b3b71fbe4a88b893d0a86"
BASE = HERE.parent / "artifacts/benchmarks/v1/faquad"
WORK = BASE / "predictions"
PLAN = HERE / "faquad-plan.json"
FILES = {
    "LICENSE.txt": "ca229e7d20daa1e2ae83603f763323daeff9eaf00a3445315512dea3c47a040b",
    "dev.json": "151a53fe71720a7d26024ea577f9edfd2b89d67bb7c05afbc843942cf3e7731e",
    "train.json": "33d32022638a4ad252420d44544585279903a83637a974c6fe6c2e53f1c7b294",
}
JOBS = 3


def read(split):
    path = BASE / f"{split}.json"
    require(digest(path) == FILES[path.name], "Dataset drift")
    return json.loads(path.read_text())["data"]


def tasks():
    # Build the index independently of the question to paragraph association.
    texts, queries = {}, {}
    for split in ("train", "dev"):
        for doc in read(split):
            for par in doc["paragraphs"]:
                text = par["context"].strip()
                texts[seal(text)] = text
                if split == "dev":
                    for q in par["qas"]:
                        queries[seal(q["id"])] = q["question"].strip()
    require(len(texts) == 249 and len(queries) == 63, "Population")
    keys = sorted(texts)
    pool = [texts[k] for k in keys]
    items = []
    for key, query in sorted(queries.items()):
        scores = lexical(query, pool)
        rank = sorted(range(len(pool)), key=lambda i: (-scores[i], keys[i]))
        batch = sorted(rank[:8], key=lambda i: seal([key, keys[i]]))
        inputs = {
            "query": query,
            "passages": [pool[i] for i in batch],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        require(query not in inputs["passages"], "Unexpected literal")
        items.append((key, inputs))
    return items


def plan():
    verify()
    require(digest(BASE / "LICENSE.txt") == FILES["LICENSE.txt"], "License")
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            m = verify_artifacts(name)
            require(
                m["status"] == "ok" and m["revision"] == bitext.PINS[name], "Weights"
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "isolation": network(),
        "engine": engine,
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
        "source": "https://github.com/liafacom/faquad",
        "revision": REVISION,
        "files": FILES,
        "license": "CC BY 4.0, FaQuAD by Sayama et al. (BRACIS 2019)",
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/faquad.py",
                "benchmarks/passage_trial.py",
                "benchmarks/peer_passages.py",
                "benchmarks/route_matrix.py",
                "benchmarks/entity_validation.py",
                "benchmarks/bitext.py",
                "benchmarks/check.py",
                "benchmarks/horizon_trial.py",
                "benchmarks/disconnected_trial.py",
                "benchmarks/paired.py",
                "benchmarks/passage_score.py",
                "benchmarks/peer_passages_score.py",
                "examples/peer_review.py",
                "examples/passage_review.py",
            )
        },
        "previous": digest(HERE / "results/peer-passages.json"),
        "partition": seal(tasks()),
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "jobs": JOBS,
        "n": 63,
        "case_seconds": 1200,
        "policy": trial.POLICY,
        "arms": trial.ARMS,
        "prompts": routes.PROMPTS,
        "selection": "Every dev question. All 38 dev and 211 train contexts as documents only. No training questions. Lexical top eight over all 249, ties by text digest. Shuffle by question ID and text digest. The reference can be absent.",
        "execution": "Three independent temporary local stores, one stdio process each. Rotate four arms by question index, preview each and analyze. Verify adaptive via diagnostic ask in PT and EN, plus CLI. No retries. Keep prediction receipts private.",
        "primary": "Identical peer policy and costs to peer-passages. Compare E5 confirmed by BM25 or MiniLM against E5 confirmed by BM25. Require higher coverage, precision at least 98% and lower total cost at ten per wrong choice, one per abstention. Score the designated paragraph, including retrieval misses as wrong when a proposal was made.",
        "secondary": "Always withhold, isolated and fused votes, adaptive ranking, source recall in the candidate pool and conditional performance, save costs at weights one and fifty, paired loss differences resampling dev documents. Preserve all ties as abstentions. Report route and transport parity.",
        "scope": "Supplemental PT-BR passage retrieval. Consumer and candidate filter outside MCP. No answer generation, official question answering score, PT-PT qualification or promotion.",
    }


async def parity(session, home, inputs, adaptive):
    common = {"inputs": inputs, "policy": trial.POLICY}
    req = {**common, "language": "pt", "capabilities": ["rerank"]}
    checks = []
    for name, prompt in zip(("pt", "en", "cli"), [*routes.PROMPTS, None], strict=True):
        t = time.monotonic()
        if prompt:
            out = await call(
                session,
                "ask",
                {"instruction": prompt, "presentation": "diagnostic", **common},
            )
        else:
            out = await asyncio.to_thread(routes.transport.cli, req)
        seconds = time.monotonic() - t
        row = routes.observation(out, req, home)
        require(
            all(
                row[k] == adaptive[k]
                for k in (
                    "status",
                    "answer",
                    "steps",
                    "models",
                    "skipped",
                    "top",
                    "code",
                )
            ),
            "Transport drift",
        )
        peak = out["execution"]["peak_tree_rss_kib"]
        require(
            seconds <= trial.POLICY["max_seconds"]
            and 0 < peak <= trial.POLICY["max_mib"] * 1024,
            "Limits",
        )
        checks.append(
            {
                "transport": name,
                "answer": row["answer"],
                "seconds": seconds,
                "peak": peak,
                "loads": len(row["models"]),
            }
        )
    return checks


async def shard(offset, engine):
    with bitext.store(bitext.ENCODERS) as home:
        require(fingerprint() == engine, "Engine")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                "Discovery",
            )
            for i, (key, inputs) in enumerate(tasks()):
                if i % JOBS != offset:
                    continue
                start = time.monotonic()
                arms = list(trial.ARMS)
                split = i % len(arms)
                replies = {}
                for arm in arms[split:] + arms[:split]:
                    replies[arm] = await trial.predict(
                        session, home, "por", inputs, arm
                    )
                adaptive = replies["adaptive"]
                suggestions = peers.choices(adaptive)
                checks = await parity(session, home, inputs, adaptive)
                seconds = time.monotonic() - start
                require(seconds <= 1200, "Case time")
                save(
                    WORK / f"{i:02}.json",
                    {
                        "key": key,
                        "input": seal(inputs),
                        "replies": replies,
                        "suggestions": suggestions,
                        "checks": checks,
                        "seconds": seconds,
                    },
                )
                print(i, round(seconds, 2), file=sys.stderr, flush=True)


def worker(offset, engine):
    asyncio.run(shard(offset, engine))


def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    WORK.mkdir()
    t = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        jobs = [pool.submit(worker, j, pin["engine"]) for j in range(JOBS)]
        for job in jobs:
            job.result()
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == pin["n"] and plan() == pin, "Coverage")
    save(
        WORK / "seal",
        {"plan": digest(PLAN), "files": files, "wall": time.monotonic() - t},
    )
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
        print(digest(PLAN))
    else:
        require(sys.argv[1:] == ["run"], "Choose pin or run")
        run()
