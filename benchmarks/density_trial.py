"""Preserve original field competitors while varying translation availability."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import commerce_trial as c
import field_disagreement as d
import history_read
from check import HERE, LOCK, digest, require, verify
from horizon_trial import save

DESIGN = HERE / "density-design.json"
PLAN = HERE / "density-plan.json"
DATA = c.ROOT / "density.json"
WORK = c.ROOT / "density-results"
VIEWS = {"half": 16, "quarter": 8, "sparse": 4, "none": 0}
b = c.b


def read():
    design = b.read(history_read.DESIGN) | {"subjects": b.read(DESIGN)["subjects"]}
    return history_read.read(design)


def previous():
    files = ["rows.json", "commerce.json", "units.json", "scale.json"]
    earlier = [b.read(c.ROOT / f) for f in files]
    titles = {
        row[1]
        for dataset in earlier[:2]
        for records in dataset["data"].values()
        for row in records.values()
    }
    for pairs in [*earlier[2]["rows"].values(), earlier[3]["rows"]]:
        titles.update(line for pair in pairs for line in pair)
    return {" ".join(line.split()).casefold() for line in titles}, {
        f: digest(c.ROOT / f) for f in files
    }


def partition(keys):
    ids = sorted(keys, key=lambda k: (b.seal(["density-v1", k]), k))
    require(len(ids) >= 64, "Insufficient subjects")
    left = ids[:32]
    return {
        v: [
            sorted(side, key=lambda k, j=j: (b.seal(["side", j, k]), k))
            for j, side in enumerate((left, left[:n] + ids[32 + n : 64]))
        ]
        for v, n in VIEWS.items()
    }


def inventory():
    data = b.read(DATA)["data"]
    values, excluded, counts = c.h.prepare(data)
    titles, sources = previous()
    reused = {
        k
        for group in values.values()
        for k, row in group.items()
        if row[0].casefold() in titles
    }
    counts["prior_extra"] = len(reused - excluded)
    groups = []
    for subject in b.read(DESIGN)["subjects"]:
        keys = (
            {k for k, row in data["en"].items() if row[0] == subject}
            - excluded
            - reused
        )
        require(all(data["pt"][k][0] == subject for k in keys), "Topic")
        groups.append(
            {"subject": subject, "available": len(keys), "cases": partition(keys)}
        )
    return groups, values, counts, sources


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "sparse-matching", "Consumer")
    interface = b.network()
    groups, _, counts, sources = inventory()
    prior = b.read(c.PLAN)
    helpers = {k + ".py": v for k, v in prior["helpers"].items()}
    helpers.update(
        {
            k: digest(HERE / k)
            for k in [
                "density_trial.py",
                "density_score.py",
                "field_disagreement.py",
                "heading_audit.py",
                "keyed_guard.py",
                "commerce_audit.py",
                "horizon_trial.py",
                "density-design.json",
                "results/field-disagreement.json",
            ]
        }
    )
    require(all(digest(HERE / k) == v for k, v in helpers.items()), "Helper drift")
    with b.bitext.store(d.ARMS):
        for name in d.ARMS:
            info = b.verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[name],
                "Weights",
            )
        engine = b.fingerprint()
    return {
        "lock": LOCK,
        "design": b.read(DESIGN),
        "inputs": digest(DATA),
        "snapshot": b.read(history_read.DESIGN)["files"],
        "prior": sources,
        "counts": counts,
        "partition": b.seal(groups),
        "eligible": {g["subject"]: g["available"] for g in groups},
        "engine": engine,
        "interface": interface,
        "pins": {a: b.bitext.PINS[a] for a in d.ARMS},
        "consumer": "sparse-matching",
        "policy": {a: c.single(a) for a in d.ARMS},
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
        "helpers": helpers,
        "case_seconds": 1200,
    }


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [digest(WORK / str(i)) for i in range(len(b.read(PLAN)["eligible"]))],
    }


async def run():
    frozen = b.read(PLAN)
    require(frozen == pin(), "Design drift")
    groups, values, _, _ = inventory()
    WORK.mkdir()
    with b.bitext.store(d.ARMS) as home:
        require(b.fingerprint() == frozen["engine"], "Engine")
        async with b.server() as (client, protocol):
            for i, group in enumerate(groups):
                start = time.monotonic()
                cases = {}
                views = list(VIEWS)
                offset = i % len(views)
                for j, v in enumerate(views[offset:] + views[:offset]):
                    rows = {}
                    for arm in d.ARMS[:: 1 if j % 2 == 0 else -1]:
                        rows[arm] = await c.request(
                            client,
                            home,
                            group["cases"][v],
                            values,
                            arm,
                            i == 0 and v == "half",
                        )
                    cases[v] = rows
                    print(i, v, round(time.monotonic() - start, 1), flush=True)
                elapsed = time.monotonic() - start
                require(elapsed < frozen["case_seconds"], "Timeout")
                save(
                    WORK / str(i),
                    {"protocol": protocol, "elapsed": elapsed, "cases": cases},
                )
    require(frozen == pin(), "Drift")
    save(WORK / "seal", receipt())


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "read":
        with DATA.open("x") as f:
            print(json.dumps(read(), sort_keys=True, allow_nan=False), file=f)
    elif action == "pin":
        save(PLAN, pin())
    elif action == "run":
        asyncio.run(run())
    else:
        raise SystemExit("read | pin | run")
