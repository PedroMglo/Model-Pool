"""Private, network-isolated MCP index build. No judgments, bodies or candidate ranks."""

import asyncio
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import entity_validation as transport
from check import HERE, LOCK, call, digest, require, server, verify
from cqa_trial import REVISIONS
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/cqa-android"
WORK = ROOT / "vectors"
PLAN = HERE / "title-vectors-plan.json"
FILES = {
    "corpus/android/corpus/corpus-00000-of-00001.parquet": "bd6a1bcf27e89b8a6794ef0784c4f2d67dcd67b0017ebacad7fa4079d63c4a7c",
    "corpus/android/queries/queries-00000-of-00001.parquet": "7953481aa6b695c7f44f7d1be37104bb77986b321ddbe9e84315cd34cd929866",
    "qrels/android/test.tsv": "8965c2259e76144f857a36b197f2dedf073e838c5196e6720990ba10251e322b",
}
JOBS = 7
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 3500, "max_steps": 1}
PROMPTS = ["Vetoriza os textos", "Embed the texts"]
NAMES = bitext.ENCODERS
SHARED_SECONDS = 3600


def inventory():
    network()
    require(
        all(digest(ROOT / k) == v for k, v in FILES.items() if k.startswith("corpus/")),
        "Inputs",
    )
    data = json.loads(
        subprocess.check_output(
            [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / "title_read.py"],
            timeout=60,
        )
    )
    require(data["version"] == "26.0.1", "Reader")
    parts = {}
    for key, role, n in [("corpus", "passage", 22998), ("queries", "query", 699)]:
        rows = sorted(data[key], key=lambda x: seal(x[0]))
        parts[role] = {i: s.strip() for i, s in rows}
        require(
            len(parts[role]) == len(rows) == n
            and all(0 < len(t) <= 149 for t in parts[role].values()),
            "Inventory",
        )
    require(parts["query"].keys().isdisjoint(parts["passage"]), "IDs")
    return parts


def batches(parts):
    for role, rows in parts.items():
        values = list(rows.values())
        for start in range(0, len(values), 16):
            for name in NAMES:
                yield (
                    name,
                    role,
                    start,
                    values[start : start + 16],
                    start == 0 or start + 16 >= len(values),
                )


def plan(parts):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "title-finder", "Consumer")
    with bitext.store(NAMES):
        for name in NAMES:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    import numpy as np

    return {
        "protocol": LOCK,
        "engine": engine,
        "models": {k: bitext.PINS[k] for k in NAMES},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "title_vectors.py",
                "title_read.py",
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
        "delivery": digest(HERE / "results/delivery-marginal.json"),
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
        "source": "BEIR CQADupStack Android, Hoogeveen, Verspoor and Baldwin. Cards CC BY-SA 4.0, Stack Exchange contributions CC BY-SA by revision. Private local evaluation only.",
        "revisions": REVISIONS,
        "files": FILES,
        "cards": {k: digest(ROOT / k / "README.md") for k in ("corpus", "qrels")},
        "partition": seal(list(batches(parts))),
        "ids": {k: seal(list(v)) for k, v in parts.items()},
        "sizes": {k: len(v) for k, v in parts.items()},
        "jobs": JOBS,
        "policy": POLICY,
        "prompts": PROMPTS,
        "execution": "Full English test split. Titles and queries only. MCP preview and analyze every batch of at most 16. Force each specialist via exclusion. Compare CLI analyze and diagnostic PT/EN ask for both ends of each role/provider. No retries. No labels until all ranks sealed.",
        "budget": "One shared build including both query matrices, audit and parity up to 3600 s wall, 7 isolated single-thread CPU requests at once. Ranking up to 1200 s for all 699 queries combined. Charge full build and search to every case. Report amortized costs separately.",
        "ranking": "Fix scoring code before ranking. BM25 words, E5 cosine, MiniLM cosine, all pairs and triple via reciprocal rank fusion (k=60, best 16 positive lexical hits and best 16 per encoder, equal weights). Stable order by seal of document ID. Score every query including exact matches.",
        "primary": "Hit at eight of triple versus BM25 and each single encoder. Paired bootstrap over components linked by shared positive judgments. Require lower 95% bound above zero against all singles to consider replication. Human review only.",
        "secondary": "Hit at one and sixteen, ablations, exclusive gains and losses. Same benchmark family as English, no qualification.",
    }


def audit(out, task, home):
    name, role, _, texts, _ = task
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["models_loaded"] == ex["steps_used"] == 1
        and ex["steps"] == ["embed"]
        and not ex["generative_calls"]
        and 0 < ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Execution",
    )
    (evidence,) = out["evidence"]
    (op,) = out["operations"]
    p = evidence["provenance"]
    r = out["result"]
    require(
        evidence["capability"] == op["capability"] == "embed"
        and not evidence["depends_on"]
        and out["result_evidence"] == {"embed": [evidence["id"]]}
        and op["evidence_id"] == evidence["id"]
        and p["model"] == name
        and p["revision"] == bitext.PINS[name]
        and r["representation_id"].startswith(p["source"] + "@" + p["revision"] + ":")
        and r["role"] == role
        and r["dimension"] == 384
        and len(r["vectors"]) == len(texts)
        and all(
            len(v) == 384 and abs(sum(x * x for x in v) - 1) < 1e-4
            for v in r["vectors"]
        )
        and all(k not in json.dumps(out) for k in (str(home), str(HERE.parent))),
        "Trace",
    )
    return r


async def encode(session, task, home):
    name, role, _, texts, edges = task
    args = {
        "inputs": {"texts": texts, "embedding_role": role},
        "policy": {**POLICY, "exclude_models": [m for m in NAMES if m != name]},
    }
    req = {"language": "en", "capabilities": ["embed"], **args}
    before = time.monotonic()
    preview = await call(session, "preview", {"request": req})
    require(
        preview["status"] == "preview"
        and preview["planning"]["steps"] == ["embed"]
        and preview["execution"]["models_loaded"]
        == preview["execution"]["steps_used"]
        == 0,
        "Preview",
    )
    start = time.monotonic()
    response = await call(session, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    result = audit(response, task, home)
    costs = [response["execution"]["peak_tree_rss_kib"]]
    if edges:
        for prompt in [*PROMPTS, None]:
            t = time.monotonic()
            out = (
                await call(
                    session,
                    "ask",
                    {"instruction": prompt, "presentation": "diagnostic", **args},
                )
                if prompt
                else await asyncio.to_thread(transport.cli, req)
            )
            require(
                time.monotonic() - t <= 60 and audit(out, task, home) == result,
                "Parity",
            )
            costs.append(out["execution"]["peak_tree_rss_kib"])
    require(elapsed <= 60, "Deadline")
    return {
        "input": seal(task),
        "result": result,
        "peak": max(costs),
        "calls": len(costs),
        "analyze_seconds": elapsed,
        "seconds": time.monotonic() - before,
    }


async def lane(items):
    with bitext.store(NAMES) as home:
        async with server() as (session, version):
            require(
                "embed" in (await call(session, "capabilities", {}))["contracts"],
                "Discovery",
            )
            for j, (i, task) in enumerate(items):
                row = await encode(session, task, home)
                row.update(protocol=version, first=j == 0)
                with (WORK / f"{i}.json").open("x") as stream:
                    json.dump(row, stream, allow_nan=False, separators=(",", ":"))


def execute(items):
    asyncio.run(lane(items))


def run(action):
    start = time.monotonic()
    parts = inventory()
    pin = plan(parts)
    if action == "pin":
        save(PLAN, pin)
        return
    require(action == "run" and read(PLAN) == pin, "Plan")
    items = list(enumerate(batches(parts)))
    WORK.mkdir(mode=0o700)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(execute, [items[i::JOBS] for i in range(JOBS)]))
    require(plan(inventory()) == pin, "Final drift")
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    elapsed = time.monotonic() - start
    require(elapsed <= SHARED_SECONDS, "Build deadline")
    save(WORK / "seal", {"plan": digest(PLAN), "hashes": hashes, "seconds": elapsed})


if __name__ == "__main__":
    run(sys.argv[1])
