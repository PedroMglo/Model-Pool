"""Predeclared Q04 transfer from weekly to daily. No changes after inspection."""

import asyncio
import json
import math
import os
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from m4_inventory import DATA, INDEX, records
from m4_weekly import LIMIT, POLICY, cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.statistics import forecast

MODES = ("rolling", "local")
JOBS = 8
N = 4227
H = 14
PROMPTS = ["Prevê os próximos 14 dias", "Forecast the next 14 days"]
PARITY_STRIDE = 100


def receipt():
    verify()
    files = json.loads(INDEX.read_text())
    spec = files["archives"]["daily"]
    require(
        spec["count"] == N and spec["mase_lag"] == 1 and spec["horizon"] == H, "scope"
    )
    require(digest(DATA / "daily.zip") == spec["sha256"], "data")
    require(digest(HERE / "m4_inventory.py") == files["adapter"], "loader")
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
        "helper": digest(HERE / "m4_weekly.py"),
        "prior": digest(HERE / "results/q04-weekly.json"),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "analyze": "both modes for every series",
        "parity": "both languages and CLI, starting at T1, every 100th, both modes",
        "parallel": JOBS,
        "horizon": H,
        "tail": 1024,
        "scale": "full training mean abs first difference",
        "controls": "Naive2 with lag 1, all individual candidates and leave-one-out",
        "primary": "local vs rolling OWA, lower is better. Compare with Naive2 too.",
    }


def check(out):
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
        "operations",
    )
    return out["result"]


async def predict(session, key, history):
    started = time.monotonic()
    audit = (int(key[1:]) - 1) % PARITY_STRIDE == 0
    inputs = {"values": history[-1024:], "horizon": H}
    times = {}
    peaks = []
    bands = {}
    estimates = {}
    for mode in MODES:
        req = {
            "capabilities": ["forecast"],
            "inputs": {**inputs, "forecast_mode": mode},
            "policy": POLICY,
        }
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and plan["planning"]["forecast_mode"] == mode
            and not plan["execution"]["steps"],
            "preview",
        )
        t = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        times[mode] = time.monotonic() - t
        result = check(out)
        estimates[mode] = result["forecast"]
        bands[mode] = result["empirical_band"]
        peaks.append(out["execution"]["peak_tree_rss_kib"])
        if audit:
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {"instruction": prompt, "inputs": req["inputs"], "policy": POLICY},
                )
                require(check(other) == result, "ask parity")
            require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
    t = time.monotonic()
    base = forecast(inputs, research=True)
    require(base["forecast"] == estimates["rolling"], "control")
    estimates.update(base["candidates"])
    require(estimates["last"] == [history[-1]] * H, "Naive2")
    for member in base["candidates"]:
        estimates["without_" + member] = forecast(inputs, omit=(member,))["forecast"]
    require(estimates["local"] == estimates["without_linear_trend"], "local")
    times["components"] = time.monotonic() - t
    times["case"] = time.monotonic() - started
    require(times["case"] < LIMIT, "budget")
    return {
        "id": key,
        "parity": audit,
        "predictions": estimates,
        "bands": bands,
        "seconds": times,
        "peak": max(peaks),
    }


async def shard(series):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "local" in caps["contracts"]["forecast"]["forecast_mode"], "discover"
            )
            return [await predict(session, key, y) for key, y in series]


def worker(series):
    return asyncio.run(shard(series))


def summarize(rows, truth):
    require(set(rows) == set(truth) and rows, "universe")
    metrics = {}
    covered = dict.fromkeys(MODES, 0)
    for key, (y, target) in truth.items():
        scale = fmean(abs(x - v) for x, v in pairwise(y))
        require(scale > 0 and len(target) == H, "undefined scale")
        for name, pred in rows[key]["predictions"].items():
            pairs = list(zip(target, pred, strict=True))
            require(all(abs(x) + abs(v) > 0 for x, v in pairs), "undefined sMAPE")
            smape = fmean(200 * abs(x - v) / (abs(x) + abs(v)) for x, v in pairs)
            mase = fmean(abs(x - v) for x, v in pairs) / scale
            metrics.setdefault(name, []).append((smape, mase))
        for mode, band in rows[key]["bands"].items():
            covered[mode] += sum(
                a <= v <= b for (a, b), v in zip(band, target, strict=True)
            )
    s, m = map(fmean, zip(*metrics["last"], strict=True))
    results = {}
    for name, pairs in metrics.items():
        smape, mase = map(fmean, zip(*pairs, strict=True))
        cmp = [a[1] - b[1] for a, b in zip(metrics["local"], pairs, strict=True)]
        results[name] = {
            "smape": smape,
            "mase": mase,
            "owa": (smape / s + mase / m) / 2,
            "local_mae_wins": sum(v < 0 for v in cmp),
            "local_mae_losses": sum(v > 0 for v in cmp),
            "ties": cmp.count(0),
        }
    return {
        "count": len(rows),
        "covered": covered,
        "points": H * len(rows),
        "metrics": results,
    }


def run():
    start = time.monotonic()
    spec = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="daily-"))
    (folder / "freeze.json").write_text(json.dumps(spec, sort_keys=True))
    histories = [(key, y) for key, y, _ in records("daily")]
    require(len(histories) == N and all(len(y) >= 32 for _, y in histories), "eligible")
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        chunks = list(pool.map(worker, [histories[i::JOBS] for i in range(JOBS)]))
    rows = {r["id"]: r for chunk in chunks for r in chunk}
    require(len(rows) == N and receipt() == spec, "freeze")
    raw = folder / "predictions.json"
    raw.write_text(json.dumps(rows, sort_keys=True, allow_nan=False))
    pin = digest(raw)
    (folder / "predictions.sha256").write_text(pin)
    require(digest(raw) == pin, "seal")
    truth = {key: (y, target) for key, y, target in records("daily", score=True)}
    report = summarize(json.loads(raw.read_text()), truth)
    timing = {}
    for name in (*MODES, "components", "case"):
        values = sorted(r["seconds"][name] for r in rows.values())
        timing[name] = {
            "p50": values[math.ceil(0.5 * N) - 1],
            "p95": values[math.ceil(0.95 * N) - 1],
            "total": sum(values),
            "max": max(values),
        }
    parity = sum(r["parity"] for r in rows.values())
    return {
        **report,
        "receipt": spec,
        "sealed": pin,
        "parity": parity,
        "traces": 2 * (N + 3 * parity),
        "models_loaded": 0,
        "generative_calls": 0,
        "seconds": timing,
        "max_tree_kib": max(r["peak"] for r in rows.values()),
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
