"""Evaluate complementary alignment on full subject blocks in a second corpus."""

import asyncio
import hashlib
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import whole_trial as t
from check import HERE, LOCK, call, digest, require, verify
from history_read import DESIGN, LOCAL, ROOT

b = t.b
PLAN = HERE / "history-plan.json"
WORK = ROOT / "predictions"
JOBS = 5
TASKS = [(k, arm, 0) for k in ("question", "fields") for arm in (t.BASE, t.PEER)]
SOURCES = ("en", "pt")
CONSUMER = "subject-index"


def prepare(items):
    values = {}
    invalid = set()
    for lang in SOURCES:
        records = {}
        for key, (subject, *fields) in items[lang].items():
            question, *options = [" ".join((x or "").split()) for x in fields]
            require(len(options) == 4, "Column count")
            if any(not x or len(x) > 900 for x in [question, *options]):
                invalid.add(key)
            records[key] = (question, *sorted(options, key=lambda x: (x.casefold(), x)))
        values[lang] = records
    universe = set.union(*(set(v) for v in values.values()))
    missing = universe - set.intersection(*(set(v) for v in values.values()))
    repeated = set()
    for records in values.values():
        counts = Counter(records.values())
        repeated.update(k for k, v in records.items() if counts[v] > 1)
    exclusions = missing | invalid | repeated
    return (
        values,
        exclusions,
        {
            "missing": len(missing),
            "invalid": len(invalid),
            "duplicate": len(repeated),
            "excluded": len(exclusions),
            "universe": len(universe),
        },
    )


def partition(subject, ids):
    prefix = "v1/parallel-history/"
    ordered = sorted(
        ids, key=lambda k: (hashlib.sha256((prefix + k).encode()).hexdigest(), k)
    )
    pairs = [
        tuple(ordered[j : j + 2][:: 1 if j % 4 == 0 else -1])
        for j in range(0, len(ids) - 1, 2)
    ]
    n = math.ceil(len(pairs) / 48)
    blocks = []
    for i in range(n):
        group = pairs[i::n]
        left = [k for k, _ in group]
        blocks.append(
            {
                "subject": subject,
                "cases": {
                    v: [
                        sorted(side, key=lambda k: b.seal([prefix, j, k]))
                        for j, side in enumerate(
                            (
                                left,
                                [
                                    k if v == "partial" and u % 2 == 0 else z
                                    for u, (k, z) in enumerate(group)
                                ],
                            )
                        )
                    ]
                    for v in t.VIEWS
                },
            }
        )
    return blocks


def inventory(design, items):
    values, excluded, counts = prepare(items)
    blocks = []
    universe = set().union(*(set(d) for d in items.values()))
    audit = {}
    for subject in design["subjects"]:
        keys = {
            k
            for k in universe
            if any(k in side and side[k][0] == subject for side in items.values())
        }
        ids = keys - excluded
        require(all(items["en"][k][0] == items["pt"][k][0] for k in ids), "Subject")
        current = partition(subject, ids)
        audit[subject] = {
            "total": len(keys),
            "excluded": len(keys & excluded),
            "unpaired": len(ids) % 2,
            "sizes": [len(row["cases"]["partial"][0]) for row in current],
        }
        blocks.extend(current)
    require(
        sum(s["total"] for s in audit.values()) == counts["universe"]
        and all(s["sizes"] for s in audit.values()),
        "Population",
    )
    return blocks, values, {"total": counts, "subjects": audit}


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    design = b.read(DESIGN)
    for spec in design["files"].values():
        require(digest(ROOT / "data" / spec["file"]) == spec["sha256"], "Files")
    data = b.read(LOCAL)
    blocks, values, counts = inventory(design, data["data"])
    with b.bitext.store(b.bitext.ENCODERS):
        for k in b.bitext.ENCODERS:
            info = b.verify_artifacts(k)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[k], "Model"
            )
        engine = b.fingerprint()
    return (
        blocks,
        values,
        {
            "lock": LOCK,
            "consumer": CONSUMER,
            "dataset": design,
            "reader": data["pyarrow"],
            "input": digest(LOCAL),
            "counts": counts,
            "partition": b.seal(blocks),
            "engine": engine,
            "pins": b.bitext.PINS,
            "interface": b.network(),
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
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "history_trial.py",
                    "history_score.py",
                    "history_read.py",
                    "history-design.json",
                    "field_rescue.py",
                    "whole_score.py",
                    "whole_trial.py",
                    "option_fields.py",
                    "record_probe.py",
                    *(k + ".py" for k in b.HELPERS),
                    "belebele.py",
                )
            },
            "reference": digest(HERE / "results/alternate.json"),
            "arms": {arm: b.config(arm) for arm in b.bitext.ENCODERS},
            "tasks": [list(x) for x in TASKS],
            "prompts": b.bitext.PROMPTS,
            "rule": t.r.RULE,
            "jobs": JOBS,
            "case_seconds": t.SECONDS,
            "steps": t.LIMIT,
        },
    )


def columns(keys, values, field):
    result = []
    for lang, ids in zip(SOURCES, keys, strict=True):
        records = [values[lang][k] for k in ids]
        result.append(
            [x for row in records for x in row[1:]]
            if field
            else [r[0] for r in records]
        )
    return result


async def request(client, home, cols, arm, field, audit):
    refs = []
    try:
        for i, col in enumerate(cols):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(b.grant(path, ttl=600)["file_ref"])
        if field:
            return await t.request(client, home, refs, cols, arm, audit)
        return await b.measure(client, refs, arm, *cols, audit, str(home))
    finally:
        for ref in refs:
            b.revoke(ref)


async def execute(part):
    setup = time.monotonic()
    pin = b.read(PLAN)
    groups, values, _ = inventory(pin["dataset"], b.read(LOCAL)["data"])
    require(
        b.seal(groups) == pin["partition"] and digest(LOCAL) == pin["input"], "Drift"
    )
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["interface"],
            "Engine",
        )
        async with b.server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require("alignment_mode" in specs["contracts"]["align"], "Contract")
            cold = True
            for i in range(part, len(groups), JOBS):
                start = setup if cold else time.monotonic()
                cases = {}
                for j, view in enumerate(t.VIEWS[:: 1 if i % 2 == 0 else -1]):
                    rows = {}
                    n = (2 * i + j) % len(TASKS)
                    for mode, arm, k in TASKS[n:] + TASKS[:n]:
                        cols = columns(
                            groups[i]["cases"][view], values, mode == "fields"
                        )
                        row = await request(
                            client,
                            home,
                            cols,
                            arm,
                            mode == "fields",
                            i == 0 and view == "partial",
                        )
                        require(not row.get("error"), "Execution failed")
                        row["cold"] = cold
                        cold = False
                        rows[t.name(mode, arm, k)] = row
                    cases[view] = rows
                    print(i, view, round(time.monotonic() - start, 1), flush=True)
                elapsed = time.monotonic() - start
                require(elapsed < t.SECONDS, "Budget")
                t.f.save(
                    WORK / str(i),
                    {"protocol": protocol, "elapsed": elapsed, "cases": cases},
                )
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(execute(part))


def receipt(n):
    return {"plan": digest(PLAN), "blocks": [digest(WORK / str(i)) for i in range(n)]}


if __name__ == "__main__":
    start = time.monotonic()
    groups, _, record = pin()
    if sys.argv[1:] == ["plan"]:
        t.f.save(PLAN, record)
    elif sys.argv[1:] == ["run"]:
        require(record == b.read(PLAN), "Plan")
        WORK.mkdir()
        setup = time.monotonic() - start
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        start = time.monotonic()
        require(record == pin()[2], "Drift")
        t.f.save(
            WORK / "seal",
            {**receipt(len(groups)), "setup": setup + time.monotonic() - start},
        )
    else:
        raise ValueError("Action")
