"""Seasonal Q04 strata. Reimplement the organizers' multiplicative Naive2 benchmark."""

import argparse
import asyncio
import json
import math
import os
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from m4_inventory import DATA, INDEX, records
from m4_transfer import check
from m4_weekly import LIMIT, POLICY, cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.statistics import forecast

JOBS = 8
STRIDE = 100
PROMPTS = ["Prevê os próximos valores", "Forecast the next values"]


def naive2(y, period, horizon):
    """Lag-p ACF test, centred period averages and phase ratios for even p."""
    require(period in (4, 12), "Unsupported calendar")
    n = len(y)
    last = [y[-1]] * horizon
    if n < 3 * period:
        return last
    center = fmean(y)
    z = [v - center for v in y]
    variance = math.fsum(v * v for v in z)
    if not variance:
        return last
    acf = [
        math.fsum(a * b for a, b in zip(z, z[lag:])) / variance
        for lag in range(1, period + 1)
    ]
    threshold = 1.645 * math.sqrt((1 + 2 * math.fsum(c * c for c in acf[:-1])) / n)
    if abs(acf[-1]) <= threshold:
        return last
    half = period // 2
    ratios = [[] for _ in range(period)]
    for i in range(half, n - half):
        level = (
            0.5 * (y[i - half] + y[i + half]) + math.fsum(y[i - half + 1 : i + half])
        ) / period
        require(level > 0, "Undefined multiplicative seasonality")
        ratios[i % period].append(y[i] / level)
    phases = list(map(fmean, ratios))
    # Normalizing by the mean phase cancels when dividing by the final phase.
    return [
        y[-1] * phases[(n + j) % period] / phases[(n - 1) % period]
        for j in range(horizon)
    ]


def receipt(freq):
    verify()
    files = json.loads(INDEX.read_text())
    spec = files["archives"][freq]
    require(
        digest(DATA / f"{freq}.zip") == spec["sha256"]
        and not spec["possible_overlap_m3"],
        "source",
    )
    require(digest(HERE / "m4_inventory.py") == files["adapter"], "loader")
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "inventory": digest(INDEX),
        "helpers": {
            name: digest(HERE / name)
            for name in ("check.py", "m4_transfer.py", "m4_weekly.py")
        },
        "frequency": freq,
        "horizon": spec["horizon"],
        "period": spec["mase_lag"],
        "count": spec["count"],
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "parallel": JOBS,
        "analyze": "rolling on every series. Individual and omitted estimators in components.",
        "audit": "ask PT and EN, CLI and local analyze starting at T1, every 100th",
        "tail": 1024,
        "scale": "full training mean abs seasonal difference",
        "primary": "rolling vs Naive2 OWA. Official reference on full history, budget-matched control on tail.",
        "reference": files["reference"] + "/Benchmarks%20and%20Evaluation.R",
    }


async def predict(session, key, y, pin):
    start = time.monotonic()
    p, h = pin["period"], pin["horizon"]
    tail = y[-1024:]
    base = {"values": tail, "horizon": h, "period": p}
    req = {"capabilities": ["forecast"], "inputs": base, "policy": POLICY}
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
    control = forecast(base, research=True)
    require(control["forecast"] == result["forecast"], "component")
    preds = {
        "rolling": result["forecast"],
        "naive2": naive2(y, p, h),
        **control["candidates"],
    }
    preds["naive2_tail"] = preds["naive2"] if len(y) <= 1024 else naive2(tail, p, h)
    for name in (
        "last",
        "linear_trend",
        "recent_trend",
        "recent_mean",
        "seasonal_naive",
        "seasonal_level",
    ):
        preds["without_" + name] = (
            forecast(base, omit=(name,))["forecast"]
            if name in control["candidates"]
            else result["forecast"]
        )
    components = time.monotonic() - before
    parity = (int(key[1:]) - 1) % STRIDE == 0
    if parity:
        for prompt in PROMPTS:
            other = await call(
                session,
                "ask",
                {"instruction": prompt, "inputs": base, "policy": POLICY},
            )
            require(check(other) == result, "ask parity")
        require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
        local = await call(
            session,
            "analyze",
            {"request": dict(req, inputs=dict(base, forecast_mode="local"))},
        )
        require(
            check(local)["forecast"] == preds["without_linear_trend"], "local parity"
        )
    total = time.monotonic() - start
    require(total < LIMIT, "case budget")
    return {
        "id": key,
        "parity": parity,
        "pred": preds,
        "band": result["empirical_band"],
        "elapsed": elapsed,
        "components": components,
        "total": total,
        "peak": out["execution"]["peak_tree_rss_kib"],
    }


async def shard(series, path, pin):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        require(fingerprint() == pin["engine"], "Worker mismatch")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "local" in caps["contracts"]["forecast"]["forecast_mode"], "discover"
            )
            with path.open("x") as stream:
                for key, y in series:
                    item = await predict(session, key, y, pin)
                    stream.write(
                        json.dumps(item, allow_nan=False, separators=(",", ":")) + "\n"
                    )


def worker(args):
    asyncio.run(shard(*args))


def errors(target, pred, scale):
    pairs = list(zip(target, pred, strict=True))
    require(
        scale > 0 and all(abs(x) + abs(v) > 0 for x, v in pairs), "Undefined metric"
    )
    return fmean(200 * abs(x - v) / (abs(x) + abs(v)) for x, v in pairs), fmean(
        abs(x - v) for x, v in pairs
    ) / scale


def summarize(files, pin):
    p = pin["period"]
    truth = {}
    for key, y, target in records(pin["frequency"], score=True):
        truth[key] = (fmean(abs(x - v) for x, v in zip(y, y[p:])), target)
    metrics = defaultdict(list)
    times = defaultdict(list)
    covered = peak = parity = 0
    for path in files:
        with path.open() as stream:
            for row in map(json.loads, stream):
                scale, target = truth.pop(row["id"])
                ref = errors(target, row["pred"]["naive2"], scale)
                rolling = errors(target, row["pred"]["rolling"], scale)
                for name, pred in row["pred"].items():
                    s, m = errors(target, pred, scale)
                    metrics[name].append((s, m, *ref, rolling[1] - m))
                for name in ("total", "components", "elapsed"):
                    times[name].append(row[name])
                covered += sum(
                    a <= v <= b for (a, b), v in zip(row["band"], target, strict=True)
                )
                peak = max(peak, row["peak"])
                parity += row["parity"]
    n = pin["count"]
    require(not truth and len(metrics["rolling"]) == n, "Population")
    summary = {}
    for name, pairs in metrics.items():
        s, m, rs, rm, deltas = zip(*pairs, strict=True)
        summary[name] = {
            "cases": len(pairs),
            "smape": fmean(s),
            "mase": fmean(m),
            "owa": (fmean(s) / fmean(rs) + fmean(m) / fmean(rm)) / 2,
            "rolling_mae_wins": sum(d < 0 for d in deltas),
            "rolling_mae_losses": sum(d > 0 for d in deltas),
            "ties": deltas.count(0),
        }
    timing = {}
    for key, values in times.items():
        values.sort()
        timing[key] = {
            "p50": values[math.ceil(0.5 * n) - 1],
            "p95": values[math.ceil(0.95 * n) - 1],
            "total": sum(values),
            "max": max(values),
        }
    return {
        "count": n,
        "metrics": summary,
        "seconds": timing,
        "parity": parity,
        "traces": n + 4 * parity,
        "models_loaded": 0,
        "generative_calls": 0,
        "max_tree_kib": peak,
        "covered": covered,
        "points": n * pin["horizon"],
    }


def run(freq):
    start = time.monotonic()
    pin = receipt(freq)
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix=freq + "-"))
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    histories = [(key, y) for key, y, _ in records(freq)]
    require(
        len(histories) == pin["count"]
        and all(len(y) >= 3 * pin["period"] for _, y in histories),
        "eligible",
    )
    files = [folder / f"shard-{i}.jsonl" for i in range(JOBS)]
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                worker,
                [(histories[i::JOBS], path, pin) for i, path in enumerate(files)],
            )
        )
    require(receipt(freq) == pin, "Changed")
    manifest = folder / "predictions.json"
    hashes = {p.name: digest(p) for p in files}
    manifest.write_text(json.dumps(hashes, sort_keys=True))
    require(all(digest(p) == hashes[p.name] for p in files), "seal")
    report = summarize(files, pin)
    return {
        **report,
        "receipt": pin,
        "sealed": digest(manifest),
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("frequency", choices=("quarterly", "monthly"))
    print(json.dumps(run(parser.parse_args().frequency), indent=2, allow_nan=False))
