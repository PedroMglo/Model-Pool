"""Q04 yearly. Use analyze on all histories and predeclared transport controls."""

import asyncio
import json
import math
import os
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from m4_inventory import DATA, INDEX, records
from m4_transfer import check
from m4_weekly import LIMIT, POLICY, cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.statistics import forecast

N = 23000
JOBS = 6
PROMPTS = ["Prevê os próximos 6 anos", "Forecast the next 6 years"]
STRIDE = 100


def receipt():
    verify()
    files = json.loads(INDEX.read_text())
    spec = files["archives"]["yearly"]
    require(
        spec["count"] == N and spec["mase_lag"] == 1 and spec["horizon"] == 6, "scope"
    )
    require(
        digest(DATA / "yearly.zip") == spec["sha256"]
        and not spec["possible_overlap_m3"],
        "data",
    )
    require(digest(HERE / "m4_inventory.py") == files["adapter"], "loader")
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "helpers": {
            name: digest(HERE / name)
            for name in ("check.py", "m4_transfer.py", "m4_weekly.py")
        },
        "prior": digest(HERE / "results/q04-daily.json"),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "analyze": "rolling on every series, local in the component",
        "parity": "both languages, CLI and local analyze starting at T1, every 100th",
        "parallel": JOBS,
        "horizon": 6,
        "tail": 1024,
        "scale": "full training mean abs first difference",
        "reference": "Naive2 with lag 1. Compare individual recent predictors on eligible histories only.",
        "primary": "rolling vs Naive2 OWA, lower is better. Secondary transfer without global trend.",
    }


async def predict(session, key, history):
    t = time.monotonic()
    inputs = {"values": history[-1024:], "horizon": 6}
    req = {"capabilities": ["forecast"], "inputs": inputs, "policy": POLICY}
    plan = await call(session, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and plan["planning"]["steps"] == ["forecast"]
        and not plan["execution"]["steps"],
        "preview",
    )
    before = time.monotonic()
    out = await call(session, "analyze", {"request": req})
    result = check(out)
    elapsed = time.monotonic() - before
    before = time.monotonic()
    base = forecast(inputs, research=True)
    require(base["forecast"] == result["forecast"], "MCP parity")
    candidates = base["candidates"]
    pred = {"rolling": result["forecast"], **candidates}
    require(pred["last"] == [history[-1]] * 6, "Naive2")
    for member in ("last", "linear_trend", "recent_mean", "recent_trend"):
        pred["without_" + member] = (
            forecast(inputs, omit=(member,))["forecast"]
            if member in candidates
            else result["forecast"]
        )
    local = forecast(dict(inputs, forecast_mode="local"))
    require(local["forecast"] == pred["without_linear_trend"], "local")
    components = time.monotonic() - before
    audit = (int(key[1:]) - 1) % STRIDE == 0
    if audit:
        for prompt in PROMPTS:
            other = await call(
                session,
                "ask",
                {"instruction": prompt, "inputs": inputs, "policy": POLICY},
            )
            require(check(other) == result, "ask parity")
        require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
        second = await call(
            session,
            "analyze",
            {"request": dict(req, inputs=dict(inputs, forecast_mode="local"))},
        )
        require(check(second)["forecast"] == local["forecast"], "local parity")
    total = time.monotonic() - t
    require(total < LIMIT, "time")
    return {
        "id": key,
        "parity": audit,
        "pred": pred,
        "method": result["method"],
        "band": result["empirical_band"],
        "elapsed": elapsed,
        "components": components,
        "total": total,
        "peak": out["execution"]["peak_tree_rss_kib"],
    }


async def shard(series, path, engine):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        require(fingerprint() == engine, "shard fingerprint")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "local" in caps["contracts"]["forecast"]["forecast_mode"], "discover"
            )
            with path.open("x") as stream:
                for key, history in series:
                    row = await predict(session, key, history)
                    stream.write(
                        json.dumps(row, sort_keys=True, allow_nan=False) + "\n"
                    )


def worker(args):
    asyncio.run(shard(*args))


def metric(y, target, pred):
    scale = fmean(abs(x - v) for x, v in pairwise(y))
    pairs = list(zip(target, pred, strict=True))
    require(
        scale > 0 and len(pairs) == 6 and all(abs(x) + abs(v) > 0 for x, v in pairs),
        "defined metrics",
    )
    return (
        fmean(200 * abs(x - v) / (abs(x) + abs(v)) for x, v in pairs),
        fmean(abs(x - v) for x, v in pairs) / scale,
    )


def summarize(rows, truth):
    require(set(rows) == set(truth) and rows, "universe")
    metrics = {}
    covered = 0
    for key, (y, target) in truth.items():
        row = rows[key]
        for name, pred in row["pred"].items():
            metrics.setdefault(name, {})[key] = metric(y, target, pred)
        covered += sum(
            a <= v <= b for (a, b), v in zip(row["band"], target, strict=True)
        )
    results = {}
    for name, pairs in metrics.items():
        smape, mase = map(fmean, zip(*pairs.values(), strict=True))
        s, m = map(fmean, zip(*(metrics["last"][k] for k in pairs), strict=True))
        cmp = [metrics["rolling"][k][1] - v[1] for k, v in pairs.items()]
        results[name] = {
            "cases": len(pairs),
            "smape": smape,
            "mase": mase,
            "owa": (smape / s + mase / m) / 2,
            "rolling_mae_wins": sum(v < 0 for v in cmp),
            "rolling_mae_losses": sum(v > 0 for v in cmp),
            "ties": cmp.count(0),
        }
    return {
        "count": len(rows),
        "covered": covered,
        "points": 6 * len(rows),
        "metrics": results,
        "methods": dict(Counter(r["method"] for r in rows.values())),
    }


def run():
    start = time.monotonic()
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="yearly-"))
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    histories = [(key, y) for key, y, _ in records("yearly")]
    require(len(histories) == N and all(len(y) >= 5 for _, y in histories), "eligible")
    files = [folder / f"shard-{i}.jsonl" for i in range(JOBS)]
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                worker,
                [
                    (histories[i::JOBS], path, pin["engine"])
                    for i, path in enumerate(files)
                ],
            )
        )
    require(receipt() == pin, "Changed")
    manifest = folder / "predictions.json"
    hashes = {p.name: digest(p) for p in files}
    manifest.write_text(json.dumps(hashes, sort_keys=True))
    rows = {}
    for p in files:
        require(digest(p) == hashes[p.name], "seal")
        with p.open() as stream:
            for row in map(json.loads, stream):
                require(row["id"] not in rows, "duplicate")
                rows[row["id"]] = row
    require(len(rows) == N, "population")
    truth = {key: (y, target) for key, y, target in records("yearly", score=True)}
    report = summarize(rows, truth)
    timing = {}
    for name in ("elapsed", "components", "total"):
        values = sorted(r[name] for r in rows.values())
        timing[name] = {
            "p50": values[math.ceil(0.5 * N) - 1],
            "p95": values[math.ceil(0.95 * N) - 1],
            "total": sum(values),
            "max": max(values),
        }
    parity = sum(r["parity"] for r in rows.values())
    return {
        **report,
        "receipt": pin,
        "sealed": digest(manifest),
        "parity": parity,
        "traces": N + 4 * parity,
        "models_loaded": 0,
        "generative_calls": 0,
        "seconds": timing,
        "max_tree_kib": max(r["peak"] for r in rows.values()),
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
