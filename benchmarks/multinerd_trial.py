"""PT external transfer using the original multilingual model and a local dictionary."""

import asyncio
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import entity_gaps as gaps
import entity_validation as previous
import multinerd_pt as corpus
from check import HERE, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PLAN = HERE / "multinerd-pt-plan.json"
WORK = corpus.ROOT / "predictions"


def plan():
    verify()
    spec = json.loads(corpus.SPEC.read_text())
    require(
        digest(HERE / "multinerd_pt.py") == spec["adapter"]
        and all(
            digest(corpus.source(s)) == v["sha256"] for s, v in spec["splits"].items()
        )
        and digest(corpus.ROOT / "README.md") == spec["card"]
        and spec["splits"]["test"]["above_limit"] == 0
        and gaps.plan() == json.loads(gaps.PLAN.read_text()),
        "Inventory drift",
    )
    for model, revision in previous.original.PINS.items():
        m = verify_artifacts(model)
        require(m["status"] == "ok" and m["revision"] == revision, "Model drift")
    return {
        "lock": spec["lock"],
        "engine": fingerprint(),
        "pins": previous.original.PINS,
        "files": digest(corpus.SPEC),
        "rules": digest(gaps.PLAN),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "crossner_review.py",
                "entity_validation.py",
                "multinerd_trial.py",
                "multinerd_score.py",
                "entity_validation_score.py",
            )
        },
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
        "policy": previous.POLICY,
        "case_seconds": 1200,
        "jobs": 2,
        "prompts": previous.original.PROMPTS,
        "groups": "Consecutive 128 rows (8 x 16). Compare diagnostic ask PT and EN and CLI every 32nd group starting with group 0. No retries.",
        "priority": "Micro exact interval and class F1. Fill vs model on all official PT test sentences not repeated from train or val. Count false additions, exact complete answers gained and lost, shared errors and coverage. Secondary breakdown by label. Report all, repeated and first distinct unseen sentences.",
        "budget": "One model analysis shared across consumer variants. Include full dictionary preparation against each case limit. No extra inference on abstention.",
        "limits": "Automatic reference labels, no verified regional split or independent article IDs. Prior exposure of model to sources unknown. No promotion.",
    }


def groups():
    texts = [text for text, _ in corpus.examples("test")]
    for pos in range(0, len(texts), 128):
        yield pos, texts[pos : pos + 128]


async def predict(session, pos, texts, private):
    batches = [texts[j : j + 16] for j in range(0, len(texts), 16)]
    args = {
        "inputs": {"labels": list(corpus.LABELS), "entity_batches": batches},
        "policy": previous.POLICY,
    }
    req = {**args, "language": "pt", "capabilities": [previous.CAP]}
    preview = await call(session, "preview", {"request": req})
    provider = preview["planning"]["graph"][0]["provider"]
    require(
        preview["status"] == "preview"
        and not preview["execution"]["steps"]
        and not preview["execution"]["models_loaded"]
        and provider["id"] == previous.MODEL
        and provider["revision"] == previous.original.PINS[previous.MODEL],
        "Routing",
    )
    t = time.monotonic()
    out = await call(session, "analyze", {"request": req})
    seconds = time.monotonic() - t
    require(0 < seconds <= previous.POLICY["max_seconds"], "Deadline")
    hits = previous.checked(out, len(batches), private)
    control = pos % (128 * 32) == 0
    if control:
        controls = [
            await call(
                session, "ask", {**args, "instruction": p, "presentation": "diagnostic"}
            )
            for p in previous.original.PROMPTS
        ]
        controls.append(await asyncio.to_thread(previous.cli, req))
        require(
            all(
                previous.checked(r, len(batches), private) == hits
                and r["status"] == out["status"]
                for r in controls
            ),
            "Parity",
        )
    models = [set() for _ in texts]
    for i, a, b, label in hits:
        require(0 <= i < len(texts) and label in corpus.LABELS, "Provider output")
        models[i].add((a, b, label))
    return models, {
        "seconds": seconds,
        "batches": len(batches),
        "peak": out["execution"]["peak_tree_rss_kib"],
        "empty": not hits,
        "controls": 3 if control else 0,
    }


def combine(text, m, lexicon, terms):
    d = set(lexicon(text))
    j = d | {s for s in m if all(s[1] <= a or s[0] >= b for a, b, _ in d)}
    selections, proposals = gaps.decisions(text, m, d, terms)
    answers = dict(model=m, dictionary=d, joint=j, **selections)
    return {"groups": proposals, **{k: sorted(v) for k, v in answers.items()}}


async def shard(todo, pin):
    store = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        require(fingerprint() == pin["engine"], "Worker drift")
        start = time.monotonic()
        lookup, terms = corpus.prepare()
        prep = time.monotonic() - start
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("batch" in caps["contracts"][previous.CAP], "Discovery")
            for pos, texts in todo:
                before = time.monotonic()
                models, stats = await predict(
                    session, pos, texts, [home, str(HERE.parent)]
                )
                t = time.monotonic()
                rows = [
                    combine(text, m, lookup, terms)
                    for text, m in zip(texts, models, strict=True)
                ]
                review = time.monotonic() - t
                elapsed = time.monotonic() - before + prep
                require(elapsed <= pin["case_seconds"], "Budget")
                save(
                    WORK / f"{pos:05d}.json",
                    {
                        "start": pos,
                        "rows": rows,
                        "times": [stats],
                        "prep": prep,
                        "review": review,
                        "seconds": elapsed,
                    },
                )
                print(pos, len(rows), round(elapsed, 2), file=sys.stderr, flush=True)


def worker(args):
    asyncio.run(shard(*args))


def run():
    pin = plan()
    require(json.loads(PLAN.read_text()) == pin, "Changed plan")
    WORK.mkdir()
    start = time.monotonic()
    todo = list(groups())
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, [(todo[i::2], pin) for i in range(2)]))
    wall = time.monotonic() - start
    require(plan() == pin, "Final drift")
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == len(todo), "Incomplete")
    save(WORK / "seal", {"plan": digest(PLAN), "files": files, "wall": wall})
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
