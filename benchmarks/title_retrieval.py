"""Find Portuguese article titles for an editor looking for relevant photographs."""

import asyncio
import csv
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import passage_trial as trial
import peer_passages as peers
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

REVISION = "29b4cfcf05414992807b712d6c475be5153f6429"
FILES = {
    "LICENSE": "2e02309b4753f92f8c82002bfdff80f742bd6f0ad9a64e03c80261e81c4ec7e8",
    "README.md": "a9bac737fa6bfd177f67546937b66a194b6984cefe83081c119565869667bb9f",
    "articles.tsv": "634c03f1badbc46f18b477b04f3cde6d8bc058a679457c36bfd65c140e53afe9",
    "images.tsv": "a10a163c093007b52145d52d90def629a93ecaf33d0e5e9ad89eeb50a5456248",
    "queries.tsv": "49dd6c8d4a63cdbd2876bf78211f81d3b602536d772d0045089f2e4d94b7f9e9",
    "qrels.txt": "18bcc110b6bff5d7ac55083fcba71c41b8074166c71bee92b813fa9fa1a88588",
}
BASE = HERE.parent / "artifacts/benchmarks/v1/pt-image-ir"
WORK = BASE / "titles"
PLAN = HERE / "title-retrieval-plan.json"
JOBS = 2


def inventory():
    def read(name):
        path = BASE / f"{name}.tsv"
        require(digest(path) == FILES[path.name], "Input drift")
        with path.open(newline="") as src:
            rows = list(csv.DictReader(src, delimiter="\t"))
        require(len(rows) == len({r["id"] for r in rows}), "Duplicate id")
        return rows

    articles = read("articles")
    images = {r["id"] for r in read("images")}
    queries = {q["id"]: q["query"].strip() for q in read("queries")}
    titles = {}
    edges = []
    for r in articles:
        items = r["images"].split(",")
        require(
            r["title"].strip()
            and set(items) <= images
            and len(set(items)) == len(items),
            "Article",
        )
        titles.setdefault(r["title"].strip(), set()).update(items)
        edges.extend(items)
    require(
        set(edges) == images
        and all(queries.values())
        and not set(queries.values()) & set(titles),
        "Coverage",
    )
    counts = {
        "articles": len(articles),
        "urls": len({r["url"] for r in articles}),
        "titles": len(titles),
        "images": len(images),
        "edges": len(edges),
        "queries": len(queries),
    }
    require(list(counts.values()) == [4743, 4603, 4037, 42920, 44290, 80], "Inventory")
    return queries, titles, counts


def tasks(queries, titles):
    def group(q):
        return hashlib.sha256(f"v1/pt-image-ir/{q}".encode()).hexdigest(), q

    pool = sorted(titles, key=seal)
    output = []
    for i, key in enumerate(sorted(queries, key=group)):
        query = queries[key]
        scores = lexical(query, pool)
        rank = sorted(range(len(pool)), key=lambda j: -scores[j])
        batch = sorted(rank[:8], key=lambda j: seal([key, pool[j]]))
        inputs = {
            "query": query,
            "passages": [pool[j] for j in batch],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        output.append(("dev" if i < len(queries) // 5 else "evaluation", key, inputs))
    return output


def plan():
    verify()
    for name, value in FILES.items():
        require(digest(BASE / name) == value, "Source drift")
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    queries, titles, counts = inventory()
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
        "source": "https://github.com/LIAAD/pt-image-ir-dataset",
        "revision": REVISION,
        "files": FILES,
        "observed": counts,
        "license": "CC BY 4.0, Duarte, Campos, Proença and Branco, DOI 10.5281/zenodo.15566573",
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/title_retrieval.py",
                "benchmarks/passage_trial.py",
                "benchmarks/peer_passages.py",
                "benchmarks/route_matrix.py",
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
        "partition": seal(tasks(queries, titles)),
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "jobs": JOBS,
        "n": len(queries),
        "case_seconds": 1200,
        "policy": trial.POLICY,
        "selection": "Sort all queries by SHA256 of v1/pt-image-ir/{query id}, then id. First 16 dev, last 64 evaluation. No fitting. Use exact stripped titles, union linked images, eight highest BM25 titles over the entire index with title digest ties. Shuffle by query ID and title. Never consult image judgments during selection or prediction.",
        "execution": "Two independent offline stdio servers. Discovery, preview and one adaptive analyze per query. Apply the unchanged peer consumer in memory, including E5 and BM25 and abstention controls. No retries.",
        "primary": "Compare E5 confirmed by BM25 or MiniLM against E5 confirmed by BM25. Success requires at least one linked photo marked relevant. Confirmed negative only when every photo is judged negative. Others unknown. Report precision and loss bounds with all unknowns correct or wrong. Withhold costs one, error ten. Require higher coverage, lower upper cost and lower precision bound at least 98% in each partition.",
        "secondary": "Compare candidate pool with confirmed positive vs returned choice. Also show BM25 alone, E5 alone, adaptive, supported, unanimous, and always withhold. Costs one and fifty. Tied first places withhold.",
        "scope": "PT-PT title retrieval for manual review. External lexical shortlist, incomplete image judgments, no image files fetched, no visual inference or claims of official image retrieval quality. No promotion.",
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
            for i, inputs in items:
                start = time.monotonic()
                result = await trial.predict(session, home, "por", inputs, "adaptive")
                choices = peers.choices(result)
                seconds = time.monotonic() - start
                require(seconds <= 1200, "Case deadline")
                save(
                    WORK / f"{i:02}.json",
                    {
                        "input": seal(inputs),
                        "output": result,
                        "suggestions": choices,
                        "seconds": seconds,
                    },
                )
                print(i, round(seconds, 2), file=sys.stderr, flush=True)


def worker(*args):
    asyncio.run(shard(*args))


def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    items = [(i, x) for i, (_, _, x) in enumerate(tasks(*inventory()[:2]))]
    WORK.mkdir()
    t = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        jobs = [pool.submit(worker, items[j::JOBS], pin["engine"]) for j in range(JOBS)]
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
