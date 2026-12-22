"""Frozen bilingual measurement trial. Write only offsets and resource accounting."""

import asyncio
import json
import math
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import commerce_trial as c
from check import HERE, LOCK, call, digest, require, verify
from units_read import DESIGN, LOCAL

b, k = c.b, c.k
PLAN = HERE / "units-plan.json"
WORK = LOCAL.parent / "units-results"
NAMES = (*b.bitext.ENCODERS, "consensus")
ARMS = [name + suffix for name in NAMES for suffix in ("", ".guard")]
CONSUMER = "measure-check"
JOBS = 3
# The perturbation writer deliberately accepts a narrower grammar than the engine.
TOKEN = re.compile(
    r"(?<![\w+−\-.,:/])(?P<value>[1-9][0-9]{0,5})\s*(?P<unit>%|km|cm|mm|mg|kg|mL|ml|ms|L|g|m|s)(?![\w/^])"
)


def alteration(left, right):
    source = {m.groups() for m in TOKEN.finditer(left)}
    for m in TOKEN.finditer(right):
        if m.groups() in source:
            start, end = m.span("value")
            if start and right[:start].rstrip()[-1:].isdigit():
                continue
            return right[:start] + str(int(m["value"]) + 1) + right[end:]
    return None


def blocks(data):
    all_cases = []
    for name in b.read(DESIGN)["sources"]:
        rows = sorted(data[name], key=b.seal)
        if len(rows) < 2:
            continue
        n = math.ceil(len(rows) / 64)
        for i in range(n):
            pairs = rows[i::n]
            order = sorted(
                range(len(pairs)), key=lambda j: b.seal(["units", name, i, j])
            )
            left, right = map(list, zip(*pairs, strict=True))
            edits = {j: x for j, (a, z) in enumerate(pairs) if (x := alteration(a, z))}
            selected = list(edits)[::2]
            cases = {"clean": [left, [right[j] for j in order]]}
            if selected:
                cases["changed"] = [
                    left,
                    [edits[j] if j in selected else right[j] for j in order],
                ]
            for cols in cases.values():
                require(
                    all(
                        len("\n".join(col)) <= 100000 and len(set(col)) == len(col)
                        for col in cols
                    ),
                    "Layout",
                )
            all_cases.append(
                {
                    "name": name,
                    "i": i,
                    "order": order,
                    "changed": selected,
                    "views": cases,
                }
            )
    return all_cases


def accounting():
    groups, values, _ = c.inventory()
    require(
        c.receipt()
        == b.read(c.WORK / "seal")
        == b.read(HERE / "results/commerce.json")["receipt"],
        "Accounting source",
    )
    return {
        view: [
            [x for key in ids for x in values[lang][key]]
            for lang, ids in zip(c.h.SOURCES, keys, strict=True)
        ]
        for view, keys in groups[9]["cases"].items()
    }


def config(arm):
    name = arm.split(".")[0]
    cfg = b.config(name) if name != "record_review" else k.ARGS
    settings = {"alignment_guard": "quantities"} if arm.endswith(".guard") else {}
    return {
        "inputs": {**cfg["inputs"], "alignment_unit": "line", **settings},
        "policy": {**cfg["policy"], "max_steps": 64},
    }


def freeze():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    data = b.read(LOCAL)
    require(data["design"] == digest(DESIGN), "Design")
    parts = blocks(data["rows"])
    with b.bitext.store(b.bitext.ENCODERS):
        for model in b.bitext.ENCODERS:
            info = b.verify_artifacts(model)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[model],
                "Model",
            )
        engine = b.fingerprint()
    helpers = {
        **b.read(c.PLAN)["helpers"],
        **{
            a: digest(HERE / (a + ".py"))
            for a in (
                "units_read",
                "units_trial",
                "units_score",
                "eac_alignment",
                "bitext_score",
            )
        },
    }
    require(
        all(v == digest(HERE / (a + ".py")) for a, v in helpers.items()), "Helper drift"
    )
    return {
        "lock": LOCK,
        "consumer": CONSUMER,
        "engine": engine,
        "pins": b.bitext.PINS,
        "sources": {a: v for a, v in data.items() if a != "rows"},
        "helpers": helpers,
        "input": digest(LOCAL),
        "partition": b.seal(parts),
        "layout": [
            [x["name"], x["i"], len(x["order"]), len(x["changed"])] for x in parts
        ],
        "accounting": b.seal(accounting()),
        "interface": b.network(),
        "jobs": JOBS,
        "timeout": 1200,
        "arms": {
            arm: config(arm) for arm in [*ARMS, "record_review", "record_review.guard"]
        },
        "prompts": b.bitext.PROMPTS,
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


def extract(out, cols, arm):
    name = arm.split(".")[0]
    names = [name] if name in NAMES[:2] else NAMES[:2]
    if name == "record_review":
        row = k.extract(out, cols)
    else:
        ex = out["execution"]
        if out["status"] == "abstain":
            code = out["error"]["code"]
            require(
                code in ("insufficient_alignment_support", "ambiguous_alignment")
                and not out.get("result")
                and not out.get("evidence")
                and not ex["generative_calls"]
                and out["failure_trace"]["worker_attempts"] == 2 * len(names),
                "Refusal",
            )
            row = {
                "links": [],
                "reason": code,
                "steps": ex["steps_used"],
                "peak": ex["peak_tree_rss_kib"],
                "loads": ex["models_loaded"],
            }
        else:
            require(out["status"] == "ok", "Inference")
            row = b.bitext.check(
                out, *cols, names, config(arm)["inputs"]["alignment_mode"]
            )
        require(
            row["steps"]
            == 1 + len(names) * sum((len(side) + 15) // 16 for side in cols)
            and row["loads"] == len(names) * 2
            and 0 < row["peak"] <= 3500 * 1024,
            "Costs",
        )
    if out["status"] == "ok":
        audit = out["result"].get("quantity_check")
        require(bool(audit) == arm.endswith(".guard"), "Guard")
        if audit:
            row["audit"] = audit
    return row


async def request(client, refs, cols, arm, parity, home):
    args = {**config(arm), "file_refs": refs}
    req = {"capabilities": ["align"], **args}
    pre = await call(client, "preview", {"request": req})
    plan = pre["planning"]
    steps = plan["cost_review"]["required_steps"]
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and plan.get("alignment_guard") == args["inputs"].get("alignment_guard"),
        "Preview",
    )
    for extra, code in [
        ({"risk": "critical"}, "independent_verification_unavailable"),
        ({"max_steps": steps - 1}, "step_budget"),
    ]:
        denial = await call(
            client,
            "analyze",
            {"request": {**req, "policy": {**args["policy"], **extra}}},
        )
        require(
            denial.get("error", {}).get("code") == code
            and denial["execution"]["models_loaded"] == 0
            and not denial["execution"]["generative_calls"]
            and not denial.get("result"),
            "Denial",
        )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    seconds = time.monotonic() - start
    row = extract(out, cols, arm)
    require(0 < seconds <= 120 and steps <= row["steps"] <= 64, "Budget")
    others = []
    if parity:
        for text in b.bitext.PROMPTS:
            others.append(
                await call(
                    client,
                    "ask",
                    {**args, "instruction": text, "presentation": "diagnostic"},
                )
            )
        others.append(await asyncio.to_thread(b.cli, req))
        for other in others:
            check = extract(other, cols, arm)
            require(
                other.get("result") == out.get("result")
                and all(v == row[q] for q, v in check.items() if q != "peak"),
                "Parity",
            )
    payload = json.dumps([pre, out, *others])
    require(all(x not in payload for x in [str(home), *refs]), "Private references")
    return {**row, "seconds": seconds, "denials": 2, "parity": len(others)}


async def run(part):
    start = time.monotonic()
    pin = b.read(PLAN)
    groups = blocks(b.read(LOCAL)["rows"])
    require(b.seal(groups) == pin["partition"], "Inventory")
    groups.append({"name": "accounting", "i": 0, "views": accounting()})
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["interface"],
            "Engine",
        )
        async with b.server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require(
                "quantities" in specs["contracts"]["align"]["alignment_guard"],
                "Discovery",
            )
            for j in range(part, len(groups), JOBS):
                item = groups[j]
                cases = {}
                arms = (
                    ARMS
                    if item["name"] != "accounting"
                    else ["record_review", "record_review.guard"]
                )
                for u, (view, cols) in enumerate(
                    list(item["views"].items())[:: 1 if j % 2 == 0 else -1]
                ):
                    refs = []
                    try:
                        for side, col in enumerate(cols):
                            path = home / f"{side}.txt"
                            path.write_text("\n".join(col))
                            refs.append(b.grant(path, ttl=1200)["file_ref"])
                        rows = {}
                        n = (2 * j + u) % len(arms)
                        for arm in arms[n:] + arms[:n]:
                            audit = (
                                item["i"] == 0 and view == "clean" and arm == ARMS[1]
                            )
                            rows[arm] = await request(
                                client, refs, cols, arm, audit, home
                            )
                        cases[view] = rows
                        print(
                            j,
                            item["name"],
                            view,
                            round(time.monotonic() - start, 1),
                            flush=True,
                        )
                    finally:
                        for ref in refs:
                            b.revoke(ref)
                elapsed = time.monotonic() - start
                require(elapsed < pin["timeout"], "Case time")
                k.t.f.save(
                    WORK / str(j),
                    {"protocol": protocol, "elapsed": elapsed, "cases": cases},
                )
                start = time.monotonic()
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [
            digest(WORK / str(i)) for i in range(1 + len(b.read(PLAN)["layout"]))
        ],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        k.t.f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Drift")
        WORK.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        k.t.f.save(WORK / "seal", receipt())
    else:
        raise SystemExit("freeze | run")
