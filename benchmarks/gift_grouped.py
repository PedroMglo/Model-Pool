"""Q05 independent multiseries configurations with up to 10,000 origins each."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import call, digest, require, server
from gift_single import DATA, INDEX, PARTS, PERIOD, POLICY, PROMPTS, receipt, summarize

JOBS = 4
LIMIT = 10000


def selection():
    entries = json.loads(INDEX.read_text())["entries"]
    return {
        k: v
        for k, v in json.loads(PARTS.read_text())["partitions"].items()
        if v["series"] > 1 and v["origins"] <= LIMIT and not entries[k]["overlap"]
    }


def origins(targets):
    from gift_partitions import batches

    entries = json.loads(INDEX.read_text())["entries"]
    for key, meta in selection().items():
        entry = entries[key]
        h = entry["horizon"]
        n = 0
        for batch in batches(entry):
            for series in batch.column("target"):
                values = series.as_py()
                for step in range(meta["windows"], 0, -1):
                    start = len(values) - h * step
                    segment = values[start : start + h] if targets else values[:start]
                    clean = [
                        x if x is not None and math.isfinite(x) else None
                        for x in segment
                    ]
                    yield [key, n, clean]
                    n += 1
        require(n == meta["origins"], "Missing origins")


def load(mode):
    p = subprocess.run(
        [str(DATA / "reader/bin/python"), str(Path(__file__).resolve()), mode],
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )
    return {(key, i): values for key, i, values in json.loads(p.stdout)}


def freeze():
    pin = receipt()
    pin["helpers"]["gift_single.py"] = pin["adapter"]
    pin.update(
        adapter=digest(Path(__file__)),
        scope=sorted(selection()),
        workers=JOBS,
        population="all independent configurations with multiple series and up to 10000 origins",
        interfaces="analyze each mode, ask PT/EN and CLI parity at indices 0,100,... on rolling when finite",
        history="last 1024 values, no period below 3 full cycles. Scale on full history. No imputation.",
        codes="zero scale omitted only from MASE. No seasonal reference without one complete cycle.",
    )
    return pin


async def predict(session, key, index, history, h):
    from m4_transfer import check
    from m4_weekly import cli

    from model_pool_mcp.statistics import forecast

    start = time.monotonic()
    if None in history:
        return {"error": "history"}
    freq = key.split("/")[1]
    period = PERIOD[freq]
    lag = 12 if freq == "M" else 1
    scale = fmean(abs(x - y) for x, y in zip(history[lag:], history))
    x = history[-1024:]
    base = {"values": x, "horizon": h}
    if len(x) >= 3 * period:
        base["period"] = period
    modes = ["rolling", "local"]
    if h <= period and len(x) >= 6 * period:
        modes += ["phase", "phase_peak"]
    predictions = {"persistence": [x[-1]] * h}
    if len(x) >= period:
        predictions["seasonal"] = [x[-period + i % period] for i in range(h)]
    costs = {}
    widths = {}
    peak = 0
    audit = index % 100 == 0
    for mode in modes:
        inputs = dict(base, forecast_mode=mode)
        req = {"capabilities": ["forecast"], "inputs": inputs, "policy": POLICY}
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview" and not plan["execution"]["steps"], "preview"
        )
        t = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        result = check(out)
        costs[mode] = time.monotonic() - t
        peak = max(peak, out["execution"]["peak_tree_rss_kib"])
        predictions[mode] = result["forecast"]
        widths[mode] = result["empirical_band"]
        if mode == "rolling" and audit:
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {"instruction": prompt, "inputs": inputs, "policy": POLICY},
                )
                require(check(other) == result, "ask parity")
            require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
    begin = time.monotonic()
    control = forecast(base, research=True)
    require(control["forecast"] == predictions["rolling"], "control")
    for member, individual in control["candidates"].items():
        predictions["single_" + member] = individual
        predictions["without_" + member] = forecast(base, omit=(member,))["forecast"]
    require(predictions["local"] == predictions["without_linear_trend"], "local")
    return {
        "scale": scale,
        "predictions": predictions,
        "bands": widths,
        "cost": costs,
        "peak": peak,
        "components": time.monotonic() - begin,
        "total": time.monotonic() - start,
        "audit": audit,
    }


async def shard(todo, path, pin):
    from model_pool_mcp.policy import fingerprint

    entries = json.loads(INDEX.read_text())["entries"]
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        require(fingerprint() == pin["engine"], "Worker")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("forecast" in caps["contracts"], "discover")
            with path.open("x") as stream:
                for (key, i), series in todo:
                    row = await predict(
                        session, key, i, series, entries[key]["horizon"]
                    )
                    require(row.get("total", 0) < pin["case_seconds"], "Cost")
                    stream.write(
                        json.dumps([key, i, row], sort_keys=True, allow_nan=False)
                        + "\n"
                    )


def worker(args):
    asyncio.run(shard(*args))


def describe(rows, truth):
    report = summarize(rows, truth)
    scaled = Counter()
    for key, i, row in rows:
        if row.get("error") or not row["scale"] or None in truth[key, i]:
            continue
        scaled.update((key, method) for method in row["predictions"])
    for key, group in report["groups"].items():
        for name, result in group["methods"].items():
            result["scaled_cases"] = scaled[key, name]
    return report


def run():
    start = time.monotonic()
    pin = freeze()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="grouped-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    tasks = list(load("history").items())
    require(
        len(tasks) == sum(v["origins"] for v in selection().values()), "Origin count"
    )
    files = [folder / f"shard-{i}.jsonl" for i in range(JOBS)]
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                worker, [(tasks[i::JOBS], path, pin) for i, path in enumerate(files)]
            )
        )
    require(freeze() == pin, "Drift")
    manifest = folder / "predictions.json"
    hashes = {p.name: digest(p) for p in files}
    manifest.write_text(json.dumps(hashes, sort_keys=True))
    require(all(digest(p) == hashes[p.name] for p in files), "Seal")
    rows = sorted(
        json.loads(line) for p in files for line in p.read_text().splitlines()
    )
    truth = load("targets")
    require([(k, i) for k, i, _ in rows] == sorted(truth), "Population")
    success = [row for _, _, row in rows if "cost" in row]
    durations = sorted(row["total"] for row in success)
    audit = sum(r["audit"] for r in success)
    return {
        "receipt": pin,
        "sealed": digest(manifest),
        **describe(rows, truth),
        "parity": audit,
        "traces": sum(len(r["cost"]) for r in success) + audit * 3,
        "models_loaded": 0,
        "generative_calls": 0,
        "predicted": len(success),
        "seconds": {
            name: sum(row["cost"].get(name, 0) for row in success)
            for name in ("rolling", "local", "phase", "phase_peak")
        },
        "component_seconds": sum(r["components"] for r in success),
        "peak_kib": max(r["peak"] for r in success),
        "case_max": max(durations),
        "p50": durations[math.ceil(0.5 * len(success)) - 1],
        "p95": durations[math.ceil(0.95 * len(success)) - 1],
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1] in ("history", "targets"), "selector")
        print(json.dumps(list(origins(sys.argv[1] == "targets")), allow_nan=False))
    else:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(run(), indent=2, allow_nan=False))
