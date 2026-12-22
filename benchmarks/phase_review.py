"""Q01 full statistical replay plus real stdio parity on each client's first origin."""

import argparse
import asyncio
import json
import os
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
from check import HERE, LOCK, call, digest, require, server
from electricity import HORIZON, PAST, PERIOD, clients

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.seasonal import MEMBERS, phase_batch


def metrics(values, truth, capacity):
    alerts = values.max(axis=1) > capacity
    events = truth.max(axis=1) > capacity
    hits = alerts & events
    return {
        "tp": int(hits.sum()),
        "fp": int((alerts & ~events).sum()),
        "fn": int((events & ~alerts).sum()),
        "mae": float(abs(values - truth).mean()),
        "peak_mae": float(abs(values.max(axis=1) - truth.max(axis=1)).mean()),
        "lead_minutes_sum": int(
            ((truth[hits] > capacity).argmax(axis=1) + 1).sum() * 15
        ),
    }


def replay(x, y, cap):
    out = phase_batch(x, PERIOD, HORIZON)
    candidates = out["candidates"]
    predictions = {name: candidates[:, k] for k, name in enumerate(MEMBERS)}
    peak = phase_batch(x, PERIOD, HORIZON, peak=True)
    predictions["phase_peak"] = peak["forecast"]
    predictions["analog"] = peak["candidates"][:, 1]
    predictions["phase"] = out["forecast"]
    predictions["best_single"] = candidates[
        np.arange(len(x)), out["losses"].argmin(axis=1)
    ]
    predictions["mean"] = candidates.mean(axis=1)
    for name in MEMBERS:
        predictions["without_" + name] = phase_batch(x, PERIOD, HORIZON, omit=(name,))[
            "forecast"
        ]
    metrics_by_name = {k: metrics(pred, y, cap) for k, pred in predictions.items()}
    return {
        "origins": len(x),
        "uses_team": int(((out["weights"] > 0).sum(axis=1) > 1).sum()),
        "band_coverage": float((abs(y - out["forecast"]) <= out["widths"]).mean()),
        "peak_coverage": float((abs(y - peak["forecast"]) <= peak["widths"]).mean()),
        "metrics": metrics_by_name,
    }, {k: predictions[k][0] for k in ("phase", "phase_peak")}


async def audit(session, values, cap, target, forecast):
    results = {}
    for mode in ("phase", "phase_peak", "rolling"):
        request = {
            "schema_version": 1,
            "capabilities": ["stats", "anomalies", "forecast", "capacity_plan"],
            "inputs": {
                "values": values.tolist(),
                "capacity": float(cap),
                "period": PERIOD,
                "horizon": HORIZON,
                "forecast_mode": mode,
            },
            "policy": {
                "max_steps": 4,
                "max_seconds": 30,
                "max_mib": 1024,
                "max_threads": 1,
            },
        }
        start = time.monotonic()
        response = await call(session, "analyze", {"request": request})
        elapsed = 1000 * (time.monotonic() - start)
        execution = response["execution"]
        require(
            response["status"] == "ok"
            and execution["steps"] == request["capabilities"]
            and execution["models_loaded"] == execution["generative_calls"] == 0,
            mode,
        )
        ops = {r["capability"]: r["result"] for r in response["operations"]}
        point = np.array(ops["forecast"]["forecast"])
        require(
            ops["capacity_plan"]["exceeded_steps"]
            == (np.flatnonzero(point > cap) + 1).tolist(),
            mode,
        )
        if mode in forecast:
            np.testing.assert_allclose(point, forecast[mode], rtol=1e-12, atol=1e-10)
        results[mode] = {
            **metrics(point[None, :], target[None, :], cap),
            "ms": elapsed,
            "rss_kib": execution["peak_tree_rss_kib"],
        }
    return results


async def run_batch(rows, stdio):
    reports = {}
    async with server() as (session, _):
        for name, cap, series in rows:
            windows = np.lib.stride_tricks.sliding_window_view(series, PAST + HORIZON)[
                ::HORIZON
            ]
            x, y = windows[:, :PAST], windows[:, PAST:]
            if cap is None:
                reports[name] = {"excluded": "no_positive_calibration"}
                continue
            row, pred = replay(x, y, cap)
            if stdio:
                row["stdio_first_origin"] = await audit(session, x[0], cap, y[0], pred)
            reports[name] = row
    return reports


def worker(args):
    with (
        tempfile.TemporaryDirectory() as root,
        patch.dict(os.environ, MODEL_POOL_HOME=root),
    ):
        return asyncio.run(run_batch(*args))


def aggregate(rows):
    result = {}
    for name in rows[0]:
        points = [r[name] for r in rows]
        tp, fp, fn, minutes = (
            sum(r[k] for r in points) for k in ("tp", "fp", "fn", "lead_minutes_sum")
        )
        result[name] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
            "mean_lead_minutes": minutes / tp if tp else None,
            "mae_kw": float(np.mean([r["mae"] for r in points])),
            "peak_mae_kw": float(np.mean([r["peak_mae"] for r in points])),
        }
        if "ms" in points[0]:
            result[name].update(
                p50_ms=float(np.median([r["ms"] for r in points])),
                p95_ms=float(np.quantile([r["ms"] for r in points], 0.95)),
                max_rss_kib=max(r["rss_kib"] for r in points),
            )
    return result


def run(split, jobs, stdio):
    receipt = {
        "engine": fingerprint(),
        "evaluator": digest(Path(__file__)),
        "loader": digest(HERE / "electricity.py"),
        "inventory": digest(HERE / "uci-files.json"),
        "lock": LOCK,
        "workers": jobs,
    }
    items = list(clients(split))
    # Passing only the backing rows prevents serialising overlapping views 28 times.
    pieces = [
        [(n, c, np.concatenate((x[0], y.ravel()))) for n, c, x, y in items[i::jobs]]
        for i in range(jobs)
    ]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        batches = pool.map(worker, [(piece, stdio) for piece in pieces])
        reports = {k: v for batch in batches for k, v in batch.items()}
    ready = [r for r in reports.values() if "metrics" in r]
    out = {
        "receipt": receipt,
        "split": split,
        "clients": len(items),
        "eligible": len(ready),
        "origins": sum(r["origins"] for r in ready),
        "uses_team": sum(r["uses_team"] for r in ready),
        "coverage": float(np.mean([r["band_coverage"] for r in ready])),
        "summary": aggregate([r["metrics"] for r in ready]),
        "by_client": reports,
    }
    if stdio:
        out["stdio_first_origin"] = aggregate([r["stdio_first_origin"] for r in ready])
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("split", choices=["dev", "evaluation"])
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=1)
    p.add_argument("--stdio", action="store_true")
    args = p.parse_args()
    print(json.dumps(run(args.split, args.jobs, args.stdio), sort_keys=True, indent=2))
