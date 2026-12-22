"""Run a held-out test of the conflict review rule via the project MCP."""

import asyncio
import math
import os
import sys
import time
from pathlib import Path

import units_trial as t
from check import HERE, LOCK, digest, require, verify
from scale_read import DESIGN, LOCAL

b = t.b
PLAN = HERE / "scale-plan.json"
WORK = LOCAL.with_name("scale-results")
CONSUMER = t.CONSUMER
REPLACE = {
    "km": "m",
    "m": "cm",
    "cm": "m",
    "mm": "cm",
    "mg": "g",
    "g": "kg",
    "kg": "g",
    "L": "mL",
    "mL": "L",
    "ml": "L",
    "ms": "s",
    "s": "ms",
}


def edit(left, right):
    source = {m.groups() for m in t.TOKEN.finditer(left)}
    for m in t.TOKEN.finditer(right):
        if m.groups() not in source or m["unit"] not in REPLACE:
            continue
        if right[: m.start()].rstrip()[-1:].isdigit():
            continue
        i, j = m.span("unit")
        return right[:i] + REPLACE[m["unit"]] + right[j:]


def blocks(rows):
    ordered = sorted(rows, key=b.seal)
    n = math.ceil(len(rows) / 64)
    require(n and len(rows) >= 2, "Empty")
    groups = []
    for i in range(n):
        pairs = ordered[i::n]
        order = sorted(range(len(pairs)), key=lambda j: b.seal(["scale", i, j]))
        left, right = map(list, zip(*pairs, strict=True))
        edits = {j: x for j, (a, z) in enumerate(pairs) if (x := edit(a, z))}
        views = {"clean": [left, [right[j] for j in order]]}
        if edits:
            views["changed"] = [left, [edits.get(j, right[j]) for j in order]]
        for cols in views.values():
            require(
                all(
                    len("\n".join(col)) <= 100000 and len(set(col)) == len(col)
                    for col in cols
                ),
                "Layout",
            )
        groups.append(
            {
                "name": "global_mmlu",
                "i": i,
                "order": order,
                "changed": sorted(edits),
                "views": views,
            }
        )
    return groups


def freeze():
    verify()
    data = b.read(LOCAL)
    base = b.read(t.PLAN)
    parts = blocks(data["rows"])
    require(
        data["design"] == digest(DESIGN)
        and os.getenv("MODEL_POOL_CONSUMER") == CONSUMER,
        "Protocol",
    )
    with b.bitext.store(b.bitext.ENCODERS):
        for model in b.bitext.ENCODERS:
            info = b.verify_artifacts(model)
            require(
                info["status"] == "ok" and info["revision"] == base["pins"][model],
                "Model",
            )
        engine = b.fingerprint()
    helpers = {
        **base["helpers"],
        **{
            a: digest(HERE / (a + ".py"))
            for a in (
                "scale_read",
                "scale_trial",
                "scale_score",
                "units_audit",
                "units_diagnostic",
            )
        },
    }
    require(
        all(v == digest(HERE / (a + ".py")) for a, v in helpers.items()), "Helper drift"
    )
    hardware = b.seal(
        [
            next(
                s
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
            sorted(os.sched_getaffinity(0)),
        ]
    )
    require(
        engine == base["engine"]
        and hardware == base["hardware"]
        and b.network() == base["interface"],
        "Environment",
    )
    return {
        "lock": LOCK,
        "consumer": CONSUMER,
        "engine": engine,
        "pins": b.bitext.PINS,
        "prior": digest(t.PLAN),
        "sources": {k: v for k, v in data.items() if k != "rows"},
        "helpers": helpers,
        "input": digest(LOCAL),
        "partition": b.seal(parts),
        "layout": [
            [x["name"], x["i"], len(x["order"]), len(x["changed"])] for x in parts
        ],
        "interface": b.network(),
        "jobs": 1,
        "timeout": 1200,
        "arms": {arm: t.config(arm) for arm in t.ARMS},
        "prompts": b.bitext.PROMPTS,
        "hardware": hardware,
    }


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [digest(WORK / str(i)) for i in range(len(b.read(PLAN)["layout"]))],
    }


async def run():
    pin = b.read(PLAN)
    require(freeze() == pin, "Drift")
    WORK.mkdir()
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(b.fingerprint() == pin["engine"], "Engine")
        async with b.server() as (client, protocol):
            for i, item in enumerate(blocks(b.read(LOCAL)["rows"])):
                start = time.monotonic()
                cases = {}
                for u, (view, cols) in enumerate(
                    list(item["views"].items())[:: 1 if i % 2 == 0 else -1]
                ):
                    refs = []
                    try:
                        for side, col in enumerate(cols):
                            path = home / f"{side}.txt"
                            path.write_text("\n".join(col))
                            refs.append(b.grant(path, ttl=1200)["file_ref"])
                        rows = {}
                        n = (2 * i + u) % len(t.ARMS)
                        for arm in t.ARMS[n:] + t.ARMS[:n]:
                            parity = i == 0 and view == "clean" and arm == t.ARMS[1]
                            rows[arm] = await t.request(
                                client, refs, cols, arm, parity, home
                            )
                        cases[view] = rows
                        print(i, view, round(time.monotonic() - start, 1), flush=True)
                    finally:
                        for ref in refs:
                            b.revoke(ref)
                elapsed = time.monotonic() - start
                require(elapsed < pin["timeout"], "Budget")
                t.k.t.f.save(
                    WORK / str(i),
                    {"protocol": protocol, "elapsed": elapsed, "cases": cases},
                )
        require(b.fingerprint() == pin["engine"], "Drift")
    require(pin == freeze(), "Drift")
    t.k.t.f.save(WORK / "seal", receipt())


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        t.k.t.f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit("freeze | run")
