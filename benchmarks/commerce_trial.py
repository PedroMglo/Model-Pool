"""Direct transfer to held-out subject groups of the same parallel collection."""

import asyncio
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import keyed_trial as k
from check import HERE, LOCK, call, digest, require, verify
from history_read import ROOT

b, t, h = k.b, k.t, k.old.short
DESIGN = HERE / "commerce-design.json"
PLAN = HERE / "commerce-plan.json"
DATA = ROOT / "commerce.json"
WORK = ROOT / "commerce-results"
CONSUMER = "parallel-catalogue"
ARMS = ["review", t.BASE, t.PEER]
JOBS = 4


def inventory():
    design = b.read(DESIGN)
    dataset = b.read(DATA)
    require(not set(design["subjects"]) & set(b.read(h.DESIGN)["subjects"]), "Subjects")
    for spec in design["files"].values():
        require(digest(ROOT / "data" / spec["file"]) == spec["sha256"], "Source")
    return h.inventory(design, dataset["data"])


def single(arm):
    cfg = b.config(arm)
    return {
        "inputs": {**cfg["inputs"], "alignment_records": t.r.RULE},
        "policy": {**cfg["policy"], "max_steps": 64},
    }


def freeze():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    groups, _, counts = inventory()
    with b.bitext.store(b.bitext.ENCODERS):
        for name in b.bitext.ENCODERS:
            info = b.verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[name],
                "Weights",
            )
        engine = b.fingerprint()
    helpers = {
        **b.read(k.PLAN)["helpers"],
        **{
            a: digest(HERE / (a + ".py"))
            for a in (
                "history_read",
                "commerce_trial",
                "commerce_score",
                "paired",
                "belebele_score",
            )
        },
    }
    require(all(digest(HERE / (a + ".py")) == v for a, v in helpers.items()), "Helpers")
    return {
        "lock": LOCK,
        "dataset": b.read(DESIGN),
        "inputs": digest(DATA),
        "counts": counts,
        "pyarrow": b.read(DATA)["pyarrow"],
        "engine": engine,
        "pin": b.bitext.PINS,
        "consumer": CONSUMER,
        "partition": b.seal(groups),
        "blocks": len(groups),
        "requests": {"review": k.ARGS, **{a: single(a) for a in ARMS[1:]}},
        "jobs": JOBS,
        "timeout": t.SECONDS,
        "interface": b.network(),
        "helpers": helpers,
        "hardware": b.seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                sorted(os.sched_getaffinity(0)),
            ]
        ),
    }


async def request(client, home, keys, values, arm, audit):
    if arm != "review":
        with patch.object(b, "config", return_value=single(arm)):
            return await h.request(
                client, home, h.columns(keys, values, True), arm, True, audit
            )
    cols = [
        [x for key in ids for x in values[lang][key]]
        for lang, ids in zip(h.SOURCES, keys, strict=True)
    ]
    refs = []
    try:
        for i, col in enumerate(cols):
            file = home / f"{i}.txt"
            file.write_text("\n".join(col))
            refs.append(b.grant(file, ttl=900)["file_ref"])
        return await k.request(client, refs, cols, audit, home)
    finally:
        for ref in refs:
            b.revoke(ref)


async def run(part):
    start = time.monotonic()
    groups, values, _ = inventory()
    pin = b.read(PLAN)
    require(
        b.seal(groups) == pin["partition"] and digest(DATA) == pin["inputs"], "Cases"
    )
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["interface"],
            "Engine",
        )
        async with b.server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require(
                "record_review" in specs["contracts"]["align"]["alignment_mode"],
                "Contract",
            )
            for i in range(part, len(groups), JOBS):
                cases = {}
                for j, view in enumerate(t.VIEWS[:: 1 if i % 2 == 0 else -1]):
                    rows = {}
                    n = (2 * i + j) % len(ARMS)
                    for arm in ARMS[n:] + ARMS[:n]:
                        rows[arm] = await request(
                            client,
                            home,
                            groups[i]["cases"][view],
                            values,
                            arm,
                            i == 0 and view == "partial",
                        )
                    cases[view] = rows
                    print(i, view, round(time.monotonic() - start, 1), flush=True)
                elapsed = time.monotonic() - start
                require(elapsed < t.SECONDS, "Block")
                t.f.save(
                    WORK / str(i),
                    {"protocol": protocol, "elapsed": elapsed, "cases": cases},
                )
                start = time.monotonic()
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [digest(WORK / str(i)) for i in range(b.read(PLAN)["blocks"])],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        t.f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Drift")
        WORK.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        t.f.save(WORK / "seal", receipt())
    else:
        raise SystemExit("freeze | run")
