"""Q04 weekly, all 359 series. Freeze predictions before accessing numeric targets."""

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

from check import HERE, LOCK, call, digest, require, server, verify
from m4_inventory import DATA, INDEX, records

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.statistics import forecast

POLICY = {"max_seconds": 30, "max_steps": 1, "max_mib": 1024, "max_threads": 1}
PROMPTS = ["Prevê as próximas 13 semanas", "Forecast the next 13 weeks"]
JOBS = 8
LIMIT = 180
H = 13


def receipt():
    verify()
    files = json.loads(INDEX.read_text())
    weekly = files["archives"]["weekly"]
    require(
        digest(DATA / "weekly.zip") == weekly["sha256"] and weekly["mase_lag"] == 1,
        "Archive",
    )
    require(files["adapter"] == digest(HERE / "m4_inventory.py"), "Inventory")
    return {
        "lock": LOCK,
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
        "engine": fingerprint(),
        "policy": POLICY,
        "prompts": PROMPTS,
        "parallel": JOBS,
        "case_seconds": LIMIT,
        "horizon": H,
        "scale": "full training mean abs first difference",
        "naive2": "nonseasonal, repeat last",
        "tail": 1024,
        "interfaces": ["analyze", "ask-pt", "ask-en", "cli-analyze"],
    }


def cli(req):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        check=True,
        timeout=32,
    )
    return json.loads(p.stdout)


async def predict(session, key, y):
    started = time.monotonic()
    inputs = {"values": y[-1024:], "horizon": H}
    req = {
        "capabilities": ["forecast"],
        "language": "multilingual",
        "inputs": inputs,
        "policy": POLICY,
    }
    plan = await call(session, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and plan["planning"]["steps"] == ["forecast"]
        and not plan["execution"]["steps"],
        "preview",
    )
    outputs = []
    elapsed = []
    for i in range(4):
        t = time.monotonic()
        if i == 0:
            out = await call(session, "analyze", {"request": req})
        elif i == 3:
            out = await asyncio.to_thread(cli, req)
        else:
            out = await call(
                session,
                "ask",
                {"instruction": PROMPTS[i - 1], "inputs": inputs, "policy": POLICY},
            )
        elapsed.append(time.monotonic() - t)
        require(
            out["status"] == "ok"
            and out["result_evidence"]["forecast"]
            and out["evidence"],
            "trace",
        )
        ex = out["execution"]
        require(
            ex["steps"] == ["forecast"]
            and ex["models_loaded"] == ex["generative_calls"] == 0,
            "execution",
        )
        outputs.append(out)
    result = outputs[0]["result"]
    require(all(out["result"] == result for out in outputs), "interface divergence")
    projections = {"adaptive": result["forecast"]}
    times = {}
    t = time.monotonic()
    control = forecast(inputs, research=True)
    times["all"] = time.monotonic() - t
    require(control["forecast"] == projections["adaptive"], "component mismatch")
    projections.update(control["candidates"])
    for member in control["candidates"]:
        t = time.monotonic()
        projections["without_" + member] = forecast(inputs, omit=(member,))["forecast"]
        times["without_" + member] = time.monotonic() - t
    require(projections["last"] == [y[-1]] * H, "Naive2")
    seconds = time.monotonic() - started
    require(seconds < LIMIT, "case budget")
    return {
        "id": key,
        "projections": projections,
        "method": result["method"],
        "band": result["empirical_band"],
        "seconds": seconds,
        "interfaces": elapsed,
        "components": times,
        "rss": max(out["execution"]["peak_tree_rss_kib"] for out in outputs),
    }


async def shard(series):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("forecast" in caps["contracts"], "discover")
            return [await predict(session, key, y) for key, y in series]


def worker(series):
    return asyncio.run(shard(series))


def scores(y, target, pred):
    require(len(target) == len(pred) == H, "Horizon")
    scale = fmean(abs(a - b) for a, b in zip(y, y[1:]))
    require(
        scale > 0
        and all(abs(x) + abs(v) > 0 for x, v in zip(target, pred, strict=True)),
        "undefined metric",
    )
    smape = fmean(
        200 * abs(x - v) / (abs(x) + abs(v)) for x, v in zip(target, pred, strict=True)
    )
    mase = fmean(abs(x - v) for x, v in zip(target, pred, strict=True)) / scale
    return smape, mase


def summarize(rows, truth):
    require(set(rows) == set(truth) and rows, "universe")
    metrics = {}
    covered = 0
    for key, (y, target) in truth.items():
        row = rows[key]
        for name, pred in row["projections"].items():
            metrics.setdefault(name, []).append(scores(y, target, pred))
        covered += sum(
            a <= v <= b for (a, b), v in zip(row["band"], target, strict=True)
        )
    results = {}
    ref = metrics["last"]
    require(len(ref) == len(rows), "control")
    s, m = map(fmean, zip(*ref, strict=True))
    for name, pairs in metrics.items():
        smape, mase = map(fmean, zip(*pairs, strict=True))
        cmp = [a[1] - b[1] for a, b in zip(metrics["adaptive"], pairs, strict=True)]
        results[name] = {
            "smape": smape,
            "mase": mase,
            "owa": (smape / s + mase / m) / 2,
            "adaptive_mae_wins": sum(v < 0 for v in cmp),
            "adaptive_mae_losses": sum(v > 0 for v in cmp),
            "ties": cmp.count(0),
        }
    return {
        "count": len(rows),
        "methods": dict(Counter(r["method"] for r in rows.values())),
        "covered": covered,
        "points": H * len(rows),
        "metrics": results,
    }


def run():
    start = time.monotonic()
    spec = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="weekly-"))
    print(folder, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(spec, sort_keys=True))
    histories = [(key, y) for key, y, _ in records("weekly")]
    require(
        len(histories) == 359 and all(len(y) >= 32 for _, y in histories), "eligible"
    )
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        chunks = list(pool.map(worker, [histories[i::JOBS] for i in range(JOBS)]))
    rows = {r["id"]: r for chunk in chunks for r in chunk}
    require(len(rows) == 359 and receipt() == spec, "freeze")
    raw = folder / "predictions.json"
    raw.write_text(json.dumps(rows, sort_keys=True, allow_nan=False))
    pin = digest(raw)
    (folder / "predictions.sha256").write_text(pin)
    require(digest(raw) == pin, "seal")
    truth = {key: (y, target) for key, y, target in records("weekly", score=True)}
    report = summarize(json.loads(raw.read_text()), truth)
    timing = {}
    for i, name in enumerate(spec["interfaces"]):
        values = sorted(r["interfaces"][i] for r in rows.values())
        timing[name] = {
            "p50": values[math.ceil(0.5 * len(values)) - 1],
            "p95": values[math.ceil(0.95 * len(values)) - 1],
            "total": sum(values),
        }
    return {
        **report,
        "receipt": spec,
        "sealed": pin,
        "parity": len(rows),
        "traces": len(rows) * 4,
        "models_loaded": 0,
        "generative_calls": 0,
        "seconds": timing,
        "max_tree_kib": max(r["rss"] for r in rows.values()),
        "component_seconds": {
            name: sum(r["components"][name] for r in rows.values())
            for name in next(iter(rows.values()))["components"]
        },
        "max_case_seconds": max(r["seconds"] for r in rows.values()),
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
