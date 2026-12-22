"""Direct cooperative duplicate search. No judgments or document IDs enter the MCP."""

import asyncio
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import passage_trial as trial
import route_matrix as routes
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from examples.passage_index import PassageIndex
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/cqa-english"
WORK = ROOT / "predictions"
PLAN = HERE / "cqa-plan.json"
JOBS = 6
N = 1570
FILES = {
    "corpus/english/corpus/corpus-00000-of-00001.parquet": "1b8a14acc4a2e100f1838c33dbe8e928101e4169f7c5976f09b3980fbb078ece",
    "corpus/english/queries/queries-00000-of-00001.parquet": "350f89d64998c55ac9c76162a4a49ec46495616ad1a639d94cb050d7a1f49271",
    "qrels/english/test.tsv": "d9377c26abd502f470a5ff331e36209662fc5d091fe824201e663620b5434b6a",
}
REVISIONS = {
    "cqadupstack": "e84b7220ce5a4e6c49aeb568983b0ec5a7584c2c",
    "cqadupstack-qrels": "13595a9f221256a9a21e91c8b0fed3563382b6a7",
}
ARMS = [*trial.ARMS, "local"]


def tasks():
    network()
    require(
        all(digest(ROOT / k) == v for k, v in FILES.items() if k.startswith("corpus/")),
        "Input drift",
    )
    data = json.loads(
        subprocess.check_output(
            [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / "cqa_read.py"],
            timeout=60,
        )
    )
    pool = sorted(data["corpus"], key=lambda p: seal(p[0]))
    queries = sorted(data["queries"], key=lambda p: seal(p[0]))
    documents = {key for key, _ in pool}
    require(
        data["version"] == "26.0.1"
        and len(pool) == len(documents) == 40221
        and len(queries) == len(dict(queries)) == N
        and not documents.intersection(dict(queries)),
        "Inventory",
    )
    titles = [t.strip() for _, t in pool]
    index = PassageIndex(titles)
    rows = []
    for qid, query in queries:
        query = query.strip()
        scores = index.words.scores(query)
        batch = sorted(
            (i for i, v in enumerate(scores) if v > 0), key=lambda i: -scores[i]
        )[:8]
        require(len(batch) == 8, "Missing candidates")
        top = batch[0] if scores[batch[0]] > scores[batch[1]] else None
        order = sorted(batch, key=lambda i: seal([qid, pool[i][0]]))
        inputs = {
            "query": query,
            "passages": [titles[i] for i in order],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        rows.append(
            (
                qid,
                inputs,
                [pool[i][0] for i in order],
                order.index(top) if top is not None else None,
            )
        )
    return rows, documents


def plan(items):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "duplicate-review", "Consumer")
    with bitext.store(bitext.ENCODERS):
        models = {}
        for name in bitext.ENCODERS:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
            models[name] = item["revision"]
        engine = fingerprint()
    prior = read(HERE / "sciq-plan.json")
    helpers = {
        k: digest(HERE.parent / k)
        for k in (
            "benchmarks/cqa_trial.py",
            "benchmarks/cqa_read.py",
            "benchmarks/cqa_score.py",
            "benchmarks/paired.py",
            "benchmarks/check.py",
            "benchmarks/route_matrix.py",
            "benchmarks/horizon_trial.py",
            "benchmarks/passage_trial.py",
            "benchmarks/passage_score.py",
            "benchmarks/peer_passages_score.py",
            "benchmarks/faquad_score.py",
            "benchmarks/squad_context.py",
            "benchmarks/disconnected_trial.py",
            "benchmarks/bitext.py",
            "benchmarks/" + Path(routes.transport.__file__).name,
            "examples/passage_index.py",
        )
    }
    require(
        models == prior["models"] and trial.POLICY == prior["policy"],
        "Comparator drift",
    )
    return {
        "protocol": LOCK,
        "engine": engine,
        "models": models,
        "helpers": helpers,
        "delivery": digest(HERE / "results/delivery-ocrtrace.json"),
        "development": digest(HERE / "results/sciq.json"),
        "network": network(),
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
        "files": FILES,
        "revisions": REVISIONS,
        "pyarrow": "26.0.1",
        "source": "BEIR CQADupStack English, Hoogeveen, Verspoor and Baldwin. Cards CC BY-SA 4.0, Stack Exchange contributions CC BY-SA by revision. Private local evaluation only.",
        "cards": {k: digest(ROOT / k / "README.md") for k in ("corpus", "qrels")},
        "partition": seal(items),
        "n": N,
        "corpus": 40221,
        "jobs": JOBS,
        "prompts": routes.PROMPTS,
        "policy": trial.POLICY,
        "case_seconds": 1200,
        "arms": {**trial.ARMS, "local": {"retrieval_support_limit": 1}},
        "selection": "Full test split. English queries and titles only. Top eight positive BM25 word candidates from 40221 titles. Hash document ID breaks cutoff ties. Global suggestion withheld on tied leaders. Shuffle by hash of query and document IDs. Never append a gold title. Preserve exact matches.",
        "execution": "Six isolated CPU stores. Preview and analyze all five arms in rotating order. All local requests also via diagnostic ask PT and EN, and CLI. No retries. Shared preparation charged to each case. Seal all predictions before reading positive judgments.",
        "primary": "Compare directly executed lexical limit one against adaptive. Unique first suggestion only. Positive qrel is correct, all other suggestions count as misses, including shortlist failures. Loss 10 per miss, 1 per abstention. Require >=98% precision, positive lower paired savings and no extra loads. Cluster by connected components of shared positive judgments.",
        "secondary": "Global index, native, both single-model paths, individual votes, semantic pair, full fusion, constant abstention. Count novel and lost hits, exact matches, coverage, shortlist recall, cost at 1 and 50, trace and route parity. No deployment. Incomplete judgments do not establish non-duplication.",
    }


def observe(out, req, home):
    ex = out["execution"]
    loads = ex["models_loaded"]
    require(
        loads in (0, 1)
        and ex["steps_used"] == loads + 1
        and not ex["generative_calls"]
        and all(k not in json.dumps(out) for k in (str(home), str(HERE.parent))),
        "Usage",
    )
    if out["status"] == "ok":
        row = routes.observation(out, req, home)
        result = out["result"]
        support = result["support"]
        require(
            support == out["evidence"][-1]["provenance"]["support"]
            and len(row["top"]) == 1
            and result["method"] in ("exact", "corroborated_primary"),
            "Success trace",
        )
        top = row["top"][0]
    else:
        errors = out.get("errors", out.get("issues"))
        require(
            out["status"] == "abstain"
            and out["error"]["code"] == "insufficient_evidence"
            and len(errors) == 1
            and out["failure_trace"]["worker_attempts"] == loads
            and not any(
                out.get(k)
                for k in ("result", "operations", "evidence", "result_evidence")
            ),
            "Unsafe refusal",
        )
        support = errors[0]["support"]
        top = None
    require(support["lexical_limit"] == 1, "Support")
    return {
        "answer": seal(out.get("result") or {}),
        "decision": support["decision"],
        "loads": loads,
        "top": top,
    }


async def local(session, home, x):
    args = {"inputs": {**x, "retrieval_support_limit": 1}, "policy": trial.POLICY}
    req = {"language": "en", "capabilities": ["rerank"], **args}
    pre = await call(session, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps_used"]
        and not pre["execution"]["models_loaded"]
        and pre["planning"]["retrieval_support_limit"] == 1,
        "Preview",
    )
    checks = {}
    first = None
    for channel in ("analyze", "pt", "en", "cli"):
        t = time.monotonic()
        if channel == "analyze":
            out = await call(session, "analyze", {"request": req})
        elif channel == "cli":
            out = await asyncio.to_thread(routes.transport.cli, req)
        else:
            out = await call(
                session,
                "ask",
                {
                    "instruction": routes.PROMPTS[int(channel == "en")],
                    "presentation": "diagnostic",
                    **args,
                },
            )
        seconds = time.monotonic() - t
        row = observe(out, req, home)
        if first is None:
            first = row
        require(first == row, "Transport drift")
        checks[channel] = {
            "receipt": seal(row),
            "seconds": seconds,
            "loads": row["loads"],
            "peak": out["execution"].get("peak_tree_rss_kib"),
        }
    return {
        "output": first,
        "checks": checks,
        "preview": pre["planning"]["retrieval_selection"],
    }


async def shard(items, pin, preparation):
    with bitext.store(bitext.ENCODERS) as home:
        require(fingerprint() == pin["engine"], "Engine")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "retrieval_support_limit" in caps["contracts"]["rerank"], "Discovery"
            )
            for i, (qid, x, ids, top) in items:
                start = time.monotonic()
                shift = (i // JOBS + i % JOBS) % len(ARMS)
                replies = {}
                for arm in ARMS[shift:] + ARMS[:shift]:
                    replies[arm] = (
                        await local(session, home, x)
                        if arm == "local"
                        else await trial.predict(session, home, "eng", x, arm)
                    )
                elapsed = time.monotonic() - start
                require(elapsed + preparation <= pin["case_seconds"], "Deadline")
                save(
                    WORK / f"{i:04}.json",
                    {
                        "input": seal([qid, x, ids, top]),
                        "replies": replies,
                        "seconds": elapsed,
                    },
                )


def worker(*args):
    asyncio.run(shard(*args))


def run():
    t = time.monotonic()
    items, _ = tasks()
    pin = plan(items)
    require(read(PLAN) == pin, "Plan drift")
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
    files = {path.name: digest(path) for path in WORK.glob("*.json")}
    require(len(files) == N and pin == plan(items), "Incomplete")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "files": files,
            "preparation": preparation,
            "wall": time.monotonic() - start,
        },
    )
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan(tasks()[0]))
        print(digest(PLAN))
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
