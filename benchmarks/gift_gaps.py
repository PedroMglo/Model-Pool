"""Separate Q05 robustness stratum. Only histories excluded before prediction."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, call, digest, require, server
from gift_single import DATA, INDEX, PARTS, PERIOD, POLICY, PROMPTS, receipt

JOBS = 5
STRIDE = 500


def previous():
    return [HERE / "results" / f"q05-{p}.json" for p in ("grouped", "weather")]


def population():
    return {
        k: g["missing_history"]
        for path in previous()
        for k, g in json.loads(path.read_text())["groups"].items()
        if g["missing_history"]
    }


def freeze():
    pin = receipt()
    pin["helpers"]["gift_single.py"] = pin["adapter"]
    pin.update(
        adapter=digest(Path(__file__)),
        workers=JOBS,
        previous={p.name: digest(p) for p in previous()},
        scope=population(),
        modes=["rolling"],
        primary="separate diagnostic on previously excluded histories. Tail MASE with lag 1 for daily and 12 for monthly.",
        exclusions="last 1024 only, no imputation. Refuse below three full recent cycles. Missing targets omitted. Zero scales omitted only from MASE.",
        interfaces=f"preview and analyze all, ask PT/EN and CLI parity on eligible original indices divisible by {STRIDE}",
        controls=["persistence", "seasonal"],
    )
    return pin


def export(worker, targets):
    from gift_partitions import batches

    parts = json.loads(PARTS.read_text())["partitions"]
    specs = json.loads(INDEX.read_text())["entries"]
    for key in sorted(population()):
        spec = specs[key]
        h = spec["horizon"]
        i = 0
        for batch in batches(spec):
            for series in batch.column("target"):
                y = series.as_py()
                for step in range(parts[key]["windows"], 0, -1):
                    index = i
                    i += 1
                    if index % JOBS != worker:
                        continue
                    end = len(y) - step * h
                    if all(x is not None and math.isfinite(x) for x in y[:end]):
                        continue
                    z = y[end : end + h] if targets else y[max(0, end - 1024) : end]
                    values = [
                        x if x is not None and math.isfinite(x) else None for x in z
                    ]
                    print(json.dumps([key, index, values], allow_nan=False))
        require(i == parts[key]["origins"], "Count")


@contextmanager
def stream(worker, mode):
    with subprocess.Popen(
        [
            str(DATA / "reader/bin/python"),
            str(Path(__file__).resolve()),
            str(worker),
            mode,
        ],
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            yield map(json.loads, proc.stdout)
            require(proc.wait(timeout=60) == 0, "Reader")
        finally:
            if proc.poll() is None:
                proc.terminate()


async def predict(session, key, i, x, h):
    from m4_transfer import check
    from m4_weekly import cli

    freq = key.split("/")[1]
    period = PERIOD[freq]
    start = max((j + 1 for j, v in enumerate(x) if v is None), default=0)
    tail = x[start:]
    inputs = {"forecast_history": x, "period": period, "horizon": h}
    req = {"capabilities": ["forecast"], "policy": POLICY, "inputs": inputs}
    plan = await call(session, "preview", {"request": req})
    out = await call(session, "analyze", {"request": req})
    if len(tail) < 3 * period:
        for response in (plan, out):
            require(
                response["status"] == "error"
                and response["error"]["code"] == "insufficient_data"
                and not response["execution"]["steps"],
                "Unsafe refusal",
            )
        return {"error": "insufficient_data"}
    result = check(out)
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"]["history_window"] == result["history_window"]
        and result["history_window"]["observations"] == len(tail),
        "Window",
    )
    audit = i % STRIDE == 0
    if audit:
        for prompt in PROMPTS:
            other = await call(
                session,
                "ask",
                {"instruction": prompt, "inputs": inputs, "policy": POLICY},
            )
            require(check(other) == result, "ask parity")
        require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
    lag = 12 if freq == "M" else 1
    return {
        "scale": fmean(abs(a - b) for a, b in zip(tail[lag:], tail)),
        "rolling": result["forecast"],
        "persistence": [tail[-1]] * h,
        "seasonal": [tail[-period + j % period] for j in range(h)],
        "bands": result["empirical_band"],
        "observations": len(tail),
        "peak": out["execution"]["peak_tree_rss_kib"],
        "audit": audit,
    }


async def shard(worker, path, pin):
    from model_pool_mcp.policy import fingerprint

    require(fingerprint() == pin["engine"], "Worker")
    specs = json.loads(INDEX.read_text())["entries"]
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("forecast_history" in caps["contracts"]["forecast"], "Discovery")
            with stream(worker, "history") as rows, path.open("x") as f:
                for key, i, x in rows:
                    t = time.monotonic()
                    row = await predict(session, key, i, x, specs[key]["horizon"])
                    row["seconds"] = time.monotonic() - t
                    require(row["seconds"] < pin["case_seconds"], "Cost")
                    f.write(json.dumps([key, i, row], allow_nan=False) + "\n")


def execute(args):
    asyncio.run(shard(*args))


def score(files):
    groups = {}
    costs = []
    audits = peak = traces = 0
    for worker, path in enumerate(files):
        with stream(worker, "targets") as targets, path.open() as f:
            for (key, i, r), (other, j, y) in zip(
                map(json.loads, f), targets, strict=True
            ):
                require((key, i) == (other, j) and i % JOBS == worker, "Pairing")
                costs.append(r["seconds"])
                g = groups.setdefault(
                    key,
                    {
                        "origins": 0,
                        "refused": 0,
                        "missing_target": 0,
                        "zero_scale": 0,
                        "covered": 0,
                        "methods": {},
                    },
                )
                g["origins"] += 1
                if "error" in r:
                    g["refused"] += 1
                    continue
                audits += r["audit"]
                traces += 1 + 3 * r["audit"]
                peak = max(peak, r["peak"])
                if None in y:
                    g["missing_target"] += 1
                    continue
                g["zero_scale"] += r["scale"] == 0
                g["covered"] += sum(
                    lo <= v <= hi for (lo, hi), v in zip(r["bands"], y, strict=True)
                )
                for method in ("rolling", "persistence", "seasonal"):
                    summary = g["methods"].setdefault(
                        method, {"mae_by_lead": [0.0] * len(y), "mase": 0.0}
                    )
                    errors = [abs(a - b) for a, b in zip(r[method], y, strict=True)]
                    if r["scale"]:
                        summary["mase"] += fmean(errors) / r["scale"]
                    for lead, err in enumerate(errors):
                        summary["mae_by_lead"][lead] += err
    require({k: g["origins"] for k, g in groups.items()} == population(), "Incomplete")
    for g in groups.values():
        n = g["origins"] - g["refused"] - g["missing_target"]
        scaled = n - g["zero_scale"]
        for m in g["methods"].values():
            m["mae_by_lead"] = [x / n for x in m["mae_by_lead"]]
            m["mase"] = m["mase"] / scaled if scaled else None
        g["coverage"] = (
            g.pop("covered") / (n * len(g["methods"]["rolling"]["mae_by_lead"]))
            if n
            else None
        )
        g.pop("covered", None)
    costs.sort()
    return {
        "groups": groups,
        "traces": traces,
        "parity": audits,
        "peak_kib": peak,
        "p50": costs[len(costs) // 2],
        "p95": costs[math.ceil(0.95 * len(costs)) - 1],
        "case_max": max(costs),
    }


def run():
    t = time.monotonic()
    pin = freeze()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="gaps-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    files = [folder / f"shard-{i}.jsonl" for i in range(JOBS)]
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(execute, [(i, p, pin) for i, p in enumerate(files)]))
    require(freeze() == pin, "Drift")
    seal = folder / "predictions.json"
    hashes = {p.name: digest(p) for p in files}
    seal.write_text(json.dumps(hashes, sort_keys=True))
    result = score(files)
    require(
        freeze() == pin and all(digest(p) == hashes[p.name] for p in files), "Drift"
    )
    return dict(
        receipt=pin, sealed=digest(seal), **result, wall_seconds=time.monotonic() - t
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[2] in ("history", "targets"), "selector")
        export(int(sys.argv[1]), sys.argv[2] == "targets")
    else:
        print(json.dumps(run(), indent=2, allow_nan=False))
