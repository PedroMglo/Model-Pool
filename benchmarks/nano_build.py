"""Paired, blinded index build for the complete public NanoQuora collection."""

import asyncio
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import numpy as np
from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network
from entity_validation import cli
from horizon_trial import save
from math_rank import event_counts
from math_titles import observe
from squad_context import read
from title_vectors import NAMES, PROMPTS

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/nanoquora"
WORK = ROOT / "vectors"
EVENTS = ROOT / "events"
DATA = ROOT / "data"
PLAN = HERE / "nano-build-plan.json"
POLICY = {"max_threads": 1, "max_steps": 4, "max_seconds": 60, "max_mib": 3500}
JOBS = 5
FILES = {
    "corpus": "d58cbcea8c2cfaba79b3da37c1d6ebd0ab6f692ff17c783e832e1bd1a98198f3",
    "queries": "cd353dbc4baa746dcc5c5278b704a22dfaf2491d22b32a02c142e47be72412e8",
    "qrels": "cad732a7ae59eca75c0a1e00b541bcce1b4e7ede989761363a1d4188a5f33f00",
}


def load(kind):
    names = ["corpus", "queries"] if kind == "texts" else ["qrels"]
    require(
        all(
            digest(DATA / name / "train-00000-of-00001.parquet") == FILES[name]
            for name in names
        ),
        "Files",
    )
    data = json.loads(
        subprocess.check_output(
            [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / "nano_read.py", kind],
            timeout=30,
        )
    )
    require(data.pop("version") == "26.0.1" and data.keys() == set(names), "Reader")
    return data


def inventory():
    network()
    data = load("texts")
    parts = {}
    for key, role, n in (("corpus", "passage", 5046), ("queries", "query", 50)):
        items = sorted(data[key], key=lambda row: seal(row[0]))
        parts[role] = dict(items)
        require(
            len(items) == len(parts[role]) == n
            and all(text.strip() and len(text) <= 12000 for _, text in items),
            "Inventory",
        )
    require(parts["query"].keys().isdisjoint(parts["passage"]), "IDs")
    return parts


def tasks(parts):
    for role, rows in parts.items():
        texts = list(rows.values())
        for start in range(0, len(texts), 64):
            group = texts[start : start + 64]
            for i, name in enumerate(NAMES):
                yield (
                    name,
                    role,
                    start,
                    [group[j : j + 16] for j in range(0, len(group), 16)],
                    (start // 64 + i) % 2 == 0,
                )


def plan(parts):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "nano-retrieval", "Consumer")
    install = HERE / "results/offline-vectorbatch.json"
    wheel = ROOT.parent / "rebuilt-vectorbatch/model_pool_mcp-0.5.1-py3-none-any.whl"
    check_install(wheel, read(install)["installation"]["candidate"]["wheel"])
    with bitext.store(NAMES):
        for name in NAMES:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "engine": engine,
        "archive": digest(wheel),
        "installation": digest(install),
        "consumer": "nano-retrieval",
        "network": network(),
        "python": sys.version,
        "pyarrow": "26.0.1",
        "numpy": np.__version__,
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
        "source": "zeta-alpha-ai/NanoQuoraRetrieval. English, entire published train split used as diagnostic evaluation. CC BY 4.0 card. Respect Quora non-commercial terms, local research only.",
        "revision": "2ab2d73e6c862026282808b913a34f4136928545",
        "files": FILES,
        "card": digest(DATA / "README.md"),
        "access": digest(ROOT / "ACCESS.md"),
        "inventory": digest(ROOT / "inventory.json"),
        "sizes": {k: len(v) for k, v in parts.items()},
        "ids": {k: seal(list(v)) for k, v in parts.items()},
        "partition": seal(list(tasks(parts))),
        "policy": POLICY,
        "jobs": JOBS,
        "models": {k: bitext.PINS[k] for k in NAMES},
        "prompts": PROMPTS,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "nano_read.py",
                "nano_build.py",
                "math_titles.py",
                "math_rank.py",
                "title_vectors.py",
                "entity_validation.py",
                "check.py",
                "squad_context.py",
                "bitext.py",
                "disconnected_trial.py",
                "context_migration.py",
                "retrieval_diagnostic.py",
                "horizon_trial.py",
                "observation/sitecustomize.py",
            )
        },
        "primary": "Hit at eight for protected E5 + MiniLM versus each single encoder and BM25, positive lower endpoint for each paired 95% interval. Cluster shared positives, 2000 samples, seed 20261218. Equal RRF k=60 over top 16, protect four per encoder. Stable order by seal of ID. Ordinary pair separately. Human review, no promotion.",
        "cost": "Alternate grouped first by block and provider. Compare independent MCP preview + analyze for each 16 versus groups of up to four batches under one load. Same policy with at most four charged steps and 60 s total per arm per block. Require exact ordered vectors, identical representation and at least 20% aggregate wall-time reduction per encoder. Sum response times per arm, not CPU time. First and last of each role/provider via PT/EN ask and CLI as extra controls, outside timed comparison.",
        "budget": "One shared build, all controls included up to 1200 s. Ranking up to 300 s. Charge both to every case. No retries or clipping. Fix ranking code before ranking and audit all lists before acquiring qrels.",
    }


def audit(out, name, role, groups, grouped):
    ex = out["execution"]
    (event,) = out["evidence"]
    (op,) = out["operations"]
    p = event["provenance"]
    r = out["result"]
    sizes = list(map(len, groups))
    require(
        out["status"] == "ok"
        and ex["models_loaded"] == 1
        and ex["steps_used"] == len(groups)
        and ex["steps"] == ["embed"]
        and not ex["generative_calls"]
        and 0 < ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Execution",
    )
    require(
        event["capability"] == op["capability"] == "embed"
        and not event["depends_on"]
        and out["result_evidence"] == {"embed": [event["id"]]}
        and op["evidence_id"] == event["id"]
        and p == op["provenance"]
        and p["model"] == name
        and p["revision"] == bitext.PINS[name]
        and r["representation_id"].startswith(p["source"] + "@" + p["revision"] + ":")
        and r["role"] == role
        and r["dimension"] == 384
        and len(r["vectors"]) == sum(sizes)
        and all(
            len(row) == 384 and abs(sum(x * x for x in row) - 1) < 1e-4
            for row in r["vectors"]
        )
        and str(HERE.parent) not in json.dumps(out),
        "Trace",
    )
    if grouped:
        require(
            r["batch_sizes"] == sizes
            and event["location"] == {"batch_sizes": sizes, "texts": sum(sizes)},
            "Groups",
        )
    else:
        require(len(groups) == 1 and "batch_sizes" not in r, "Legacy")
    return r


async def encode(session, name, role, groups, grouped, edge):
    inputs = {
        "embedding_role": role,
        **({"embedding_batches": groups} if grouped else {"texts": groups[0]}),
    }
    args = {
        "inputs": inputs,
        "policy": {**POLICY, "exclude_models": [m for m in NAMES if m != name]},
    }
    req = {"language": "en", "capabilities": ["embed"], **args}
    before = time.monotonic()
    preview = await call(session, "preview", {"request": req})
    planning = preview["planning"]
    require(
        preview["status"] == "preview"
        and planning["steps"] == ["embed"]
        and planning["cost_review"]["required_steps"] == len(groups)
        and preview["execution"]["models_loaded"]
        == preview["execution"]["steps_used"]
        == 0
        and planning.get("embedding_batch_sizes")
        == (list(map(len, groups)) if grouped else None),
        "Preview",
    )
    reply = await call(session, "analyze", {"request": req})
    elapsed = time.monotonic() - before
    result = audit(reply, name, role, groups, grouped)
    if edge:
        for prompt in [*PROMPTS, None]:
            start = time.monotonic()
            other = (
                await call(
                    session,
                    "ask",
                    {"instruction": prompt, "presentation": "diagnostic", **args},
                )
                if prompt
                else await asyncio.to_thread(cli, req)
            )
            require(
                time.monotonic() - start <= 60
                and audit(other, name, role, groups, grouped) == result,
                "Parity",
            )
    return result, {
        "seconds": elapsed,
        "peak": reply["execution"]["peak_tree_rss_kib"],
        "loads": 1,
        "steps": len(groups),
        "controls": 3 if edge else 0,
    }


async def block(session, task, size):
    name, role, start, groups, new_first = task
    costs = {}
    outputs = {}
    for grouped in (new_first, not new_first):
        mode = "grouped" if grouped else "single"
        costs[mode] = []
        vectors = []
        for i, batch in enumerate([groups] if grouped else [[g] for g in groups]):
            edge = (start == 0 and i == 0) or (
                start + 64 >= size and (grouped or i == len(groups) - 1)
            )
            result, cost = await encode(session, name, role, batch, grouped, edge)
            vectors.extend(result["vectors"])
            costs[mode].append(cost)
            header = {
                k: v for k, v in result.items() if k not in ("vectors", "batch_sizes")
            }
            if mode in outputs:
                require(outputs[mode] == header, "Changed representation")
            outputs[mode] = header
        outputs[mode]["vectors"] = vectors
        require(sum(x["seconds"] for x in costs[mode]) <= 60, "Block deadline")
    require(outputs["single"] == outputs["grouped"], "Changed vectors")
    return {
        "input": seal(task),
        "costs": costs,
        "result": outputs["grouped"],
        "single": seal(outputs["single"]),
    }


async def lane(items, sizes):
    with bitext.store(NAMES), observe(EVENTS):
        async with server() as (session, version):
            desc = (await call(session, "capabilities", {}))["contracts"]["embed"]
            require("embedding_batches" in desc["alternative_inputs"], "Discovery")
            for j, (i, task) in enumerate(items):
                data = await block(session, task, sizes[task[1]])
                data.update(protocol=version, first=j == 0)
                with (WORK / f"{i}.json").open("x") as f:
                    json.dump(data, f, allow_nan=False, separators=(",", ":"))


def execute(items, sizes):
    asyncio.run(lane(items, sizes))


def run(action):
    start = time.monotonic()
    parts = inventory()
    pin = plan(parts)
    require(not (DATA / "qrels").exists(), "Premature access")
    if action == "pin":
        save(PLAN, pin)
        return
    require(action == "run" and read(PLAN) == pin and not EVENTS.exists(), "Plan")
    items = list(enumerate(tasks(parts)))
    WORK.mkdir(mode=0o700)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                execute, [items[i::JOBS] for i in range(JOBS)], [pin["sizes"]] * JOBS
            )
        )
    require(plan(inventory()) == pin and not (DATA / "qrels").exists(), "Drift")
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    elapsed = time.monotonic() - start
    require(elapsed <= 1200, "Build budget")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "hashes": hashes,
            "seconds": elapsed,
            "events": digest(EVENTS),
            # The 50 queries fit one grouped request per encoder, so the
            # first and last grouped query controls coincide.
            "counts": event_counts(EVENTS, JOBS, 640 + 160 + 42, 14),
        },
    )


if __name__ == "__main__":
    run(sys.argv[1])
