"""Transfer of six-hour capacity forecasts to one independent household."""

import asyncio
import hashlib
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.seasonal import MEMBERS, phase_batch

ROOT = HERE.parent / "artifacts/benchmarks/v1/Q01"
WORK = ROOT / "household"
SOURCE = ROOT / "sceaux.zip"
SHA = "9f84b46ade8a2d8e1286ec4b2b6c2987a45a755c59f263be3b3b3d10dfbda3ff"
TEXT = "4259c9d7ece5dbee9ab8d53682baac68d791c864f0f64a52b4043cb3b90894b7"
MODES = ["rolling", "local", "phase", "phase_peak"]
PROMPTS = ["Previsão e folga de capacidade", "Forecast and headroom"]
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 1024, "max_steps": 2}
YEARS = (2008, 2009, 2010)
LIMIT = 300
CAPS = ["forecast", "capacity_plan"]


def load():
    require(digest(SOURCE) == SHA, "Source")
    with ZipFile(SOURCE) as archive:
        raw = archive.read("household_power_consumption.txt")
    require(hashlib.sha256(raw).hexdigest() == TEXT, "Input")
    first = datetime(2006, 12, 16, 17, 24)
    start = datetime(2007, 1, 1)
    skip = int((start - first).total_seconds() // 60)
    values = np.full(2075259, np.nan)
    lines = iter(raw.splitlines())
    require(next(lines).split(b";")[2] == b"Global_active_power", "Header")
    minute = timedelta(minutes=1)
    stamp = first
    for i, line in enumerate(lines):
        date, clock, active, _ = line.split(b";", 3)
        require(
            date == f"{stamp.day}/{stamp.month}/{stamp.year}".encode()
            and clock == f"{stamp.hour:02}:{stamp.minute:02}:00".encode(),
            "Minute grid",
        )
        if active not in (b"?", b""):
            values[i] = float(active)
        stamp += minute
    require(i + 1 == len(values) and not np.isinf(values).any(), "Rows")
    count = (len(values) - skip) // 15
    grid = values[skip : skip + 15 * count].reshape(-1, 15).mean(axis=1)
    return grid, {
        "minutes": len(values),
        "excluded_initial_minutes": skip,
        "incomplete_tail_minutes": len(values) - skip - 15 * count,
        "missing_minutes": int(np.isnan(values).sum()),
        "quarters": len(grid),
        "missing_quarters": int(np.isnan(grid).sum()),
    }


def partition(grid, year):
    def offset(y):
        return (datetime(y, 1, 1) - datetime(2007, 1, 1)).days * 96

    start, stop = offset(year), min(len(grid), offset(year + 1))
    calibration = grid[offset(year - 1) : start]
    valid = calibration[np.isfinite(calibration)]
    require(len(valid) and valid.max() > 0, "Calibration")
    cap = float(np.quantile(valid, 0.95, method="inverted_cdf"))
    cases = []
    counts = Counter()
    for i in range(start, stop - 23, 24):
        history, target = grid[i - 672 : i], grid[i : i + 24]
        if not np.isfinite(target).all():
            counts["target_gap"] += 1
        elif not np.isfinite(history).all():
            counts["history_gap_only"] += 1
        else:
            cases.append(i)
    return (
        {
            "total": (stop - start) // 24,
            "partial_tail_quarters": (stop - start) % 24,
            "calibration": len(valid),
            "eligible": len(cases),
            "exclusions": dict(counts),
            "partition": seal(cases),
        },
        cap,
        cases,
    )


def pin(grid, stats):
    verify()
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "olm_review.py", "household_score.py")
        },
        "doi": "https://doi.org/10.24432/C58K54",
        "credit": "Hebrail and Berard. UCI Individual Household Electric Power Consumption. CC BY 4.0",
        "sha256": SHA,
        "text": TEXT,
        "grid": stats,
        "years": {str(y): partition(grid, y)[0] for y in YEARS},
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "modes": MODES,
        "workers": len(YEARS),
        "scope": "Supplement to Q01, one household. Calendar quarters of an hour from 2007, mean kW over all 15 minutes. Previous year nearest-rank p95 on complete quarters. Test every complete nonoverlapping six-hour window from 2008, seven days of complete history, no imputation. Check gaps before scoring. Years are related.",
        "method": "Rotate four modes. Preview and analyze all eligible origins. PT and EN ask and CLI at first eligible origin each month. Also time individual phase contributors and leave-one-out controls as components. Compare strict exceedance F1, peak MAE, lead minutes, bands, errors versus rolling and costs at 1, 5 and 20 false alarms per miss. One total deadline per origin including common preparation. No models or adaptive retuning.",
    }


def extract(out, cap):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["steps"] == CAPS
        and ex["steps_used"] == 2
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["peak_tree_rss_kib"] <= 1024**2
        and all(out["result_evidence"][name] for name in CAPS),
        "Execution",
    )
    pred, plan = (out["result"][name] for name in CAPS)
    point = pred["forecast"]
    bands = pred["empirical_band"]
    require(
        len(point) == len(bands) == 24
        and plan["capacity"] == cap
        and plan["exceeded_steps"] == [i + 1 for i, v in enumerate(point) if v > cap]
        and plan["possible_excess_steps"]
        == [i + 1 for i, b in enumerate(bands) if b[1] > cap],
        "Projection",
    )
    return {"point": point, "band": bands, "alarm": bool(plan["exceeded_steps"])}


async def measure(client, x, cap, audit, index):
    results = {}
    for mode in MODES[index % 4 :] + MODES[: index % 4]:
        args = {
            "inputs": {
                "values": x.tolist(),
                "forecast_mode": mode,
                "period": 96,
                "capacity": cap,
                "horizon": 24,
            },
            "policy": POLICY,
        }
        req = {"capabilities": CAPS, **args}
        plan = await call(client, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["forecast_mode"] == mode,
            "Plan",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        row = extract(out, cap)
        checks = []
        if audit:
            for q in PROMPTS:
                other = await call(
                    client, "ask", dict(args, instruction=q, presentation="diagnostic")
                )
                checks.append(extract(other, cap) == row)
            checks.append(extract(await asyncio.to_thread(cli, req), cap) == row)
        results[mode] = dict(
            row,
            seconds=elapsed,
            peak=out["execution"]["peak_tree_rss_kib"],
            parity=checks,
        )
    for key in (*MEMBERS, "analog", *("without_" + m for m in MEMBERS)):
        solo = key in MEMBERS or key == "analog"
        peak = key == "analog"
        omit = (
            [n for n in (("level_transfer", "analog") if peak else MEMBERS) if n != key]
            if solo
            else [key[8:]]
        )
        start = time.monotonic()
        result = phase_batch(x[None, :], 96, 24, omit=omit, peak=peak)
        point = result["forecast"][0].tolist()
        results[key] = {
            "point": point,
            "seconds": time.monotonic() - start,
            "alarm": max(point) > cap,
        }
    return results


async def year_trial(year, grid, setup):
    (WORK / f"store-{year}").mkdir()
    os.environ["MODEL_POOL_HOME"] = str(WORK / f"store-{year}")
    _, cap, cases = partition(grid, year)
    months = set()
    hashes = {}
    async with server() as (client, _):
        caps = await call(client, "capabilities", {})
        require(all(c in caps["contracts"] for c in CAPS), "Discovery")
        for idx, i in enumerate(cases):
            month = (datetime(2007, 1, 1) + timedelta(minutes=i * 15)).month
            start = time.monotonic()
            rows = await measure(
                client, grid[i - 672 : i], cap, month not in months, idx
            )
            elapsed = time.monotonic() - start + setup
            require(elapsed < LIMIT, "Budget")
            months.add(month)
            p = WORK / f"{i}.json"
            with p.open("x") as f:
                json.dump({"rows": rows, "elapsed": elapsed}, f, allow_nan=False)
            hashes[p.name] = digest(p)
            if idx % 50 == 0:
                print(year, idx + 1, len(cases), file=sys.stderr, flush=True)
    return hashes


def worker(args):
    return asyncio.run(year_trial(*args))


def predict():
    start = time.monotonic()
    grid, stats = load()
    receipt = pin(grid, stats)
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    setup = time.monotonic() - start
    with ProcessPoolExecutor(max_workers=len(YEARS)) as pool:
        shards = list(pool.map(worker, [(year, grid, setup) for year in YEARS]))
    require(pin(grid, stats) == receipt and digest(SOURCE) == SHA, "Drift")
    with (WORK / "sealed.json").open("x") as f:
        json.dump(
            {"setup": setup, "hashes": {k: v for h in shards for k, v in h.items()}},
            f,
            sort_keys=True,
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["predict"]:
        predict()
    elif sys.argv[1:] == ["inventory"]:
        grid, stats = load()
        print(stats, [partition(grid, y)[0] for y in YEARS])
    else:
        raise SystemExit("inventory or predict")
