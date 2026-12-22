"""Two-stage Q06 adapter for normalized daily rows. No network or live data here."""

import asyncio
import json
import math
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

HORIZON = 7
CONTEXT = 512
POLICY = {"max_seconds": 60, "max_mib": 1024, "max_threads": 1, "max_steps": 2}
PROMPTS = [
    "Estatísticas e previsão para sete dias",
    "Statistics and forecast for seven days",
]
MODES = ("rolling", "local", "phase")
LIMIT = 300


def normalize(rows, first, days):
    """Treat absent days as gaps. A measured zero must be present in the input."""
    values = defaultdict(dict)
    for row in rows:
        day = date.fromisoformat(row["ds"])
        i = (day - first).days
        key = row["unique_id"]
        require(
            type(row["repo_id"]) is int
            and row["repo_id"] > 0
            and isinstance(row["metric"], str)
            and row["metric"].strip()
            and key == f"{row['repo_id']}:{row['metric']}"
            and type(row["y"]) is int
            and row["y"] >= 0
            and 0 <= i < days
            and i not in values[key],
            "Invalid daily observation",
        )
        values[key][i] = row["y"]
    return {k: [v.get(i) for i in range(days)] for k, v in sorted(values.items())}


def read_projection(out):
    require(out["status"] == "ok" and out.get("result_evidence"), "Result")
    ex = out["execution"]
    require(
        ex["steps"] == ["stats", "forecast"]
        and ex["models_loaded"] == ex["generative_calls"] == 0,
        "Execution",
    )
    projection = out["result"]["forecast"]["forecast"]
    require(
        len(projection) == HORIZON and all(map(math.isfinite, projection)), "Forecast"
    )
    return projection


async def measure(client, values):
    start = time.monotonic()
    require(len(values) == CONTEXT and None not in values, "Missing history")
    predictions = {
        "zero": [0] * HORIZON,
        "last": [values[-1]] * HORIZON,
        "week": values[-HORIZON:],
    }
    costs = {}
    for mode in MODES:
        base = {
            "inputs": {
                "values": values,
                "period": 7,
                "horizon": HORIZON,
                "forecast_mode": mode,
            },
            "policy": POLICY,
        }
        request = {**base, "capabilities": ["stats", "forecast"]}
        plan = await call(client, "preview", {"request": request})
        require(plan["status"] == "preview" and not plan["execution"]["steps"], "Plan")
        tick = time.monotonic()
        out = await call(client, "analyze", {"request": request})
        costs[mode] = {
            "seconds": time.monotonic() - tick,
            "peak": out["execution"]["peak_tree_rss_kib"],
        }
        prediction = read_projection(out)
        for prompt in PROMPTS:
            other = await call(
                client, "ask", dict(base, instruction=prompt, presentation="diagnostic")
            )
            require(read_projection(other) == prediction, "Ask parity")
        require(
            read_projection(await asyncio.to_thread(cli, request)) == prediction,
            "CLI parity",
        )
        predictions[mode] = prediction
    elapsed = time.monotonic() - start
    require(elapsed < LIMIT, "Case budget")
    return {"predictions": predictions, "costs": costs, "elapsed": elapsed}


async def predict(folder, cutoff, history):
    verify()
    folder.mkdir()
    context = normalize(history, cutoff - timedelta(days=CONTEXT - 1), CONTEXT)
    require(context, "Empty inventory")
    engine = fingerprint()
    pin = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {k: digest(HERE / k) for k in ("check.py", "olm_review.py")},
        "cutoff": cutoff.isoformat(),
        "history": seal(context),
        "engine": engine,
        "prompts": PROMPTS,
        "modes": list(MODES),
        "policy": POLICY,
        "horizon": HORIZON,
        "context": CONTEXT,
        "case_seconds": LIMIT,
    }
    (folder / "plan.json").write_text(json.dumps(pin, sort_keys=True))
    async with server() as (client, _):
        caps = (await call(client, "capabilities", {}))["contracts"]
        require({"forecast", "stats"} <= caps.keys(), "Discovery")
        with (folder / "predictions.jsonl").open("x") as f:
            for k, values in context.items():
                result = (
                    await measure(client, values)
                    if None not in values
                    else {"gaps": values.count(None)}
                )
                f.write(json.dumps([k, result], allow_nan=False) + "\n")
    require(fingerprint() == engine, "Engine drift")
    hashes = {
        name: digest(folder / name) for name in ("plan.json", "predictions.jsonl")
    }
    with (folder / "sealed.json").open("x") as f:
        json.dump(hashes, f, sort_keys=True)
    return digest(folder / "sealed.json")


def score(folder, commitment, read_future):
    """Verify a separately retained receipt before ever invoking the target reader."""
    path = folder / "sealed.json"
    require(digest(path) == commitment, "Receipt")
    hashes = json.loads(path.read_text())
    require(
        set(hashes) == {"plan.json", "predictions.jsonl"}
        and all(digest(folder / k) == v for k, v in hashes.items()),
        "Seal",
    )
    pin = json.loads((folder / "plan.json").read_text())
    require(
        pin["adapter"] == digest(Path(__file__)) and pin["protocol"] == LOCK, "Adapter"
    )
    first = date.fromisoformat(pin["cutoff"]) + timedelta(days=1)
    with (folder / "predictions.jsonl").open() as f:
        rows = dict(map(json.loads, f))
    targets = normalize(read_future(), first, HORIZON)
    repos = defaultdict(lambda: defaultdict(list))
    skipped = missing = 0
    elapsed = []
    for key, entry in rows.items():
        if "gaps" in entry:
            skipped += 1
            continue
        if key not in targets or None in targets[key]:
            missing += 1
            continue
        truth = targets[key]
        elapsed.append(entry["elapsed"])
        for mode, point in entry["predictions"].items():
            errors = [abs(a - b) for a, b in zip(point, truth, strict=True)]
            idle = [e for e, y in zip(errors, truth, strict=True) if y == 0]
            repos[key.split(":", 1)[0]][mode].append(
                (
                    fmean(errors),
                    abs(max(point) - max(truth)),
                    fmean(idle) if idle else None,
                )
            )
    methods = {}
    for mode in ("zero", "last", "week", *MODES):
        metrics = {}
        for i, name in enumerate(("mae", "peak_mae", "zero_day_mae")):
            by_repo = []
            for repository in repos.values():
                scores = [row[i] for row in repository[mode] if row[i] is not None]
                if scores:
                    by_repo.append(fmean(scores))
            metrics[name] = fmean(by_repo) if by_repo else None
            metrics[name + "_repositories"] = len(by_repo)
        methods[mode] = metrics
    return {
        "pin": pin,
        "commitment": commitment,
        "targets": seal(targets),
        "universe": len(rows),
        "history_gaps": skipped,
        "future_gaps": missing,
        "new_series": len(targets.keys() - rows.keys()),
        "scored": len(elapsed),
        "max_case_seconds": max(elapsed, default=None),
        "methods": methods,
    }
