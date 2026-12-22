"""Q05 secondary replications. Re-run MCP on GIFT observations, no Q01/Q04 forecasts."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, call, digest, require, server
from gift_grouped import describe
from gift_single import DATA, INDEX, PARTS, PERIOD, POLICY, PROMPTS, receipt

OVERLAP = HERE / "results/q05-overlap.json"
PERIODS = {**PERIOD, "A": None, "Q": 4}
LAGS = {"A": 1, "Q": 4, "M": 12, "D": 1, "W": 1}
JOBS = 3
FIRST = DATA / "replication-nlr7hyy8"
ORIGINAL = HERE / "archive/gift_replication_initial.py.txt"


def recovery(pin):
    """Bound uncertain in-flight origins from logged calls, before opening targets."""
    manifest = FIRST / "freeze.json"
    require(
        json.loads(manifest.read_text()) == dict(pin, adapter=digest(ORIGINAL)),
        "Original",
    )
    require(
        not list(FIRST.glob("truth-*")) and not (FIRST / "predictions.json").exists(),
        "Already sealed",
    )
    log = DATA / "replication.log"
    calls = log.read_text().count("CallToolRequest")
    known = JOBS
    counts = []
    for i in range(JOBS):
        size = 0
        with (FIRST / f"results-{i}.jsonl").open() as f:
            for _, _, row in map(json.loads, f):
                size += 1
                if not row.get("error"):
                    known += 2 + 2 * row["audit"]
        counts.append(size)
    require(known <= calls and counts == [16374, 16424, 16420], "Audit log")
    return {
        "first": digest(manifest),
        "adapter": digest(ORIGINAL),
        "files": {p.name: digest(p) for p in FIRST.glob("*.jsonl")},
        "log": digest(log),
        "calls": calls,
        "accounted": known,
        "rows": counts,
        "skip_per_worker": calls - known + 1,
        "reason": "SIGTERM. Exclude one eligible origin per unmatched call plus one in flight on EACH worker. Unknown costs and outputs. No retry.",
    }


SECOND = DATA / "replication-t8vzpm6d"
RESUMED = HERE / "archive/gift_replication_resume.py.txt"


def restart(pin):
    manifest = SECOND / "freeze.json"
    previous = pin["recovery"]
    require(
        json.loads(manifest.read_text()) == dict(pin, adapter=digest(RESUMED)), "Resume"
    )
    require(
        not list(SECOND.glob("truth-*")) and not (SECOND / "predictions.json").exists(),
        "Already sealed",
    )
    log = DATA / "replication-resume.log"
    calls = log.read_text().count("CallToolRequest")
    known = JOBS
    counts = []
    for i, size in enumerate(previous["rows"]):
        name = f"results-{i}.jsonl"
        with (SECOND / name).open() as f, (FIRST / name).open() as saved:
            for line in saved:
                require(next(f) == line, "Prefix drift")
            for _, _, row in map(json.loads, f):
                size += 1
                if not row.get("error"):
                    known += 2 + 2 * row["audit"]
        counts.append(size)
    require(
        known == 63579 and calls == 63585 and counts == [26982, 27008, 27009],
        "Second log",
    )
    return {
        "previous": digest(manifest),
        "adapter": digest(RESUMED),
        "log": digest(log),
        "calls": calls,
        "accounted": known,
        "files": {p.name: digest(p) for p in SECOND.glob("*.jsonl")},
        "rows": counts,
        "skip_per_worker": calls - known + 1,
        "reason": previous["reason"],
    }


def scope():
    return sorted(json.loads(OVERLAP.read_text())["groups"])


def freeze():
    pin = receipt()
    pin["helpers"]["gift_single.py"] = pin["adapter"]
    pin["helpers"]["gift_grouped.py"] = digest(HERE / "gift_grouped.py")
    pin.update(
        adapter=digest(Path(__file__)),
        scope=scope(),
        workers=JOBS,
        overlap=digest(OVERLAP),
        periods=PERIODS,
        scale_lags=LAGS,
        modes=["rolling"],
        primary="replication only, rolling MASE by configuration",
        controls="persistence and seasonal where at least one full cycle is available. Model period only from three cycles.",
        interfaces="preview and analyze all eligible, ask PT/EN and CLI parity at original indices 0,500,...",
    )
    pin["recovery"] = recovery(pin)
    pin["restart"] = restart(pin)
    return pin


def export(folder, targets):
    from gift_partitions import batches

    specs = json.loads(INDEX.read_text())["entries"]
    parts = json.loads(PARTS.read_text())["partitions"]
    with ExitStack() as stack:
        writers = (
            []
            if targets
            else [
                stack.enter_context((folder / f"input-{i}.jsonl").open("x"))
                for i in range(JOBS)
            ]
        )
        for t, key in enumerate(scope()):
            spec = specs[key]
            require(spec["overlap"] in ("Q01", "Q04"), "Replication")
            h = spec["horizon"]
            n = 0
            with (
                (folder / f"truth-{t}.jsonl").open("x")
                if targets
                else ExitStack() as truth
            ):
                for batch in batches(spec):
                    for row in batch.column("target"):
                        y = row.as_py()
                        for step in range(parts[key]["windows"], 0, -1):
                            start = len(y) - step * h
                            z = y[start : start + h] if targets else y[:start]
                            clean = [
                                x if x is not None and math.isfinite(x) else None
                                for x in z
                            ]
                            dest = truth if targets else writers[n % JOBS]
                            dest.write(
                                json.dumps([key, n, clean], allow_nan=False) + "\n"
                            )
                            n += 1
                require(n == parts[key]["origins"], "Missing")


async def predict(session, key, n, y, h):
    from m4_transfer import check
    from m4_weekly import cli

    if None in y:
        return {"error": "history"}
    freq = key.split("/")[1]
    period = PERIODS[freq]
    lag = LAGS[freq]
    x = y[-1024:]
    base = {"values": x, "horizon": h}
    if period and len(x) >= period * 3:
        base["period"] = period
    req = {"capabilities": ["forecast"], "policy": POLICY, "inputs": base}
    plan = await call(session, "preview", {"request": req})
    require(plan["status"] == "preview" and not plan["execution"]["steps"], "Preview")
    started = time.monotonic()
    out = await call(session, "analyze", {"request": req})
    cost = time.monotonic() - started
    result = check(out)
    audit = n % 500 == 0
    if audit:
        for prompt in PROMPTS:
            other = await call(
                session,
                "ask",
                {"instruction": prompt, "inputs": base, "policy": POLICY},
            )
            require(check(other) == result, "ask parity")
        require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
    predictions = {"rolling": result["forecast"], "persistence": [x[-1]] * h}
    if period and len(x) >= period:
        predictions["seasonal"] = [x[-period + j % period] for j in range(h)]
    return {
        "predictions": predictions,
        "scale": fmean(abs(a - b) for a, b in zip(y[lag:], y)),
        "bands": {"rolling": result["empirical_band"]},
        "cost": cost,
        "audit": audit,
        "peak": out["execution"]["peak_tree_rss_kib"],
    }


async def shard(folder, i, pin):
    from model_pool_mcp.policy import fingerprint

    specs = json.loads(INDEX.read_text())["entries"]
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        require(fingerprint() == pin["engine"], "Drift")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("forecast" in caps["contracts"], "Discovery")
            with (
                (folder / f"input-{i}.jsonl").open() as stream,
                (SECOND / f"results-{i}.jsonl").open() as saved,
                (folder / f"results-{i}.jsonl").open("x", buffering=1) as f,
            ):
                uncertain = pin["restart"]["skip_per_worker"]
                for key, n, y in map(json.loads, stream):
                    prior = next(saved, None)
                    if prior is not None:
                        k, j, _ = json.loads(prior)
                        require((k, j) == (key, n) and prior.endswith("\n"), "Prefix")
                        f.write(prior)
                        continue
                    if uncertain and None not in y:
                        uncertain -= 1
                        f.write(json.dumps([key, n, {"error": "interrupted"}]) + "\n")
                        continue
                    begin = time.monotonic()
                    r = await predict(session, key, n, y, specs[key]["horizon"])
                    r["elapsed"] = time.monotonic() - begin
                    require(r["elapsed"] < pin["case_seconds"], "Time")
                    f.write(json.dumps([key, n, r], allow_nan=False) + "\n")
                require(not uncertain and next(saved, None) is None, "Resume bounds")


def execute(args):
    asyncio.run(shard(*args))


def read(folder, targets):
    subprocess.run(
        [
            str(DATA / "reader/bin/python"),
            str(Path(__file__).resolve()),
            str(folder),
            "targets" if targets else "history",
        ],
        timeout=300,
        check=True,
    )


def run():
    from heapq import merge
    from itertools import groupby

    start = time.monotonic()
    pin = freeze()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="replication-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    read(folder, False)
    for i in range(JOBS):
        name = f"input-{i}.jsonl"
        require(digest(folder / name) == pin["recovery"]["files"][name], "Inputs")
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(execute, [(folder, i, pin) for i in range(JOBS)]))
    require(freeze() == pin, "Drift")
    files = [folder / f"results-{i}.jsonl" for i in range(JOBS)]
    hashes = {p.name: digest(p) for p in files}
    seal = folder / "predictions.json"
    seal.write_text(json.dumps(hashes, sort_keys=True))
    read(folder, True)
    groups = {}
    costs = []
    wall = []
    peak = audits = 0
    with ExitStack() as stack:
        stream = merge(*(map(json.loads, stack.enter_context(p.open())) for p in files))
        for t, (key, items) in enumerate(groupby(stream, key=lambda r: r[0])):
            rows = list(items)
            with (folder / f"truth-{t}.jsonl").open() as f:
                truth = {(k, n): z for k, n, z in map(json.loads, f)}
            require([(k, n) for k, n, _ in rows] == sorted(truth), "Population")
            groups.update(describe(rows, truth)["groups"])
            lost = sum(r.get("error") == "interrupted" for _, _, r in rows)
            groups[key]["interrupted"] = lost
            groups[key]["missing_history"] -= lost
            for _, _, r in rows:
                if r.get("error") == "interrupted":
                    continue
                wall.append(r["elapsed"])
                if not r.get("error"):
                    costs.append(r["cost"])
                    peak = max(peak, r["peak"])
                    audits += r["audit"]
    require(
        sorted(groups) == scope()
        and freeze() == pin
        and all(digest(p) == hashes[p.name] for p in files),
        "Seal",
    )
    wall.sort()
    return {
        "receipt": pin,
        "sealed": digest(seal),
        "groups": groups,
        "predicted": len(costs),
        "parity": audits,
        "traces": len(costs) + audits * 3,
        "models_loaded": 0,
        "generative_calls": 0,
        "seconds": sum(costs),
        "peak_kib": peak,
        "case_max": max(wall),
        "p50": wall[len(wall) // 2],
        "p95": wall[math.ceil(0.95 * len(wall)) - 1],
        "resume_wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        directory = Path(sys.argv[1]).resolve()
        require(
            directory.parent == DATA.resolve()
            and directory.name.startswith("replication-")
            and sys.argv[2] in ("history", "targets"),
            "Destination",
        )
        export(directory, sys.argv[2] == "targets")
    else:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(run(), indent=2, allow_nan=False))
