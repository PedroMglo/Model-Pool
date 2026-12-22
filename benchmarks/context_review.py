"""C03. Historical prediction with separate hypothetical operating ranges."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from compound_inventory import C03, INDEX, READER, TABLE, inputs, rows
from context_scale import REFERENCE, restore
from paired import paired

POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 1024, "max_steps": 1}
PROMPTS = ["Prevê os próximos valores", "Forecast the next values"]
MODES = ("history", "supplied", "neutral", "contradictory")


def ranges(bounds):
    lo, hi = bounds
    width = hi - lo
    return {
        "history": None,
        "supplied": bounds,
        "neutral": [None, None],
        "contradictory": [hi + width, hi + 2 * width],
    }


def receipt():
    from model_pool_mcp.policy import fingerprint

    verify()
    info = json.loads(INDEX.read_text())
    require(
        info["adapter"] == digest(HERE / "compound_inventory.py")
        and info["C03"]["files"]["data/structured_effects.parquet"] == digest(TABLE),
        "Source",
    )
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "conversion": digest(HERE / "context_scale.py"),
        "inventory": digest(INDEX),
        "helpers": {
            k: digest(HERE / k)
            for k in ("paired.py", "check.py", "m4_transfer.py", "m4_weekly.py")
        },
        "policy": POLICY,
        "prompts": PROMPTS,
        "case_seconds": 480,
        "scope": "All test windows with horizon <=30. Daily period 7 with three cycles, otherwise no period, minimum five final consecutive observations.",
        "strategy": "Fixed rolling method, four separate requests: unconditioned, provided macro.level_range, no bound, and disjoint equal-width range one width above supplied maximum. No micro clues, third-party forecasts or future values in inputs.",
        "metrics": "MAE by dataset in native units. Paired improvement over history by item. Clues come from future observations. No real-time forecast claim.",
        "interfaces": "preview and analyze every condition. Every 100th index with adequate history via ask PT/EN and CLI on supplied range.",
    }


def export(targets):
    for key, r in rows(targets):
        if r["n_horizon"] > 30:
            continue
        if targets:
            values = [
                x if x is not None and math.isfinite(x) else None for x in r["future"]
            ]
            require(len(values) == 30, "Horizon")
            record = [key, values]
        else:
            history, tail, levels = inputs(r)
            record = [key, history, tail, restore(history, levels)]
        print(json.dumps(record, allow_nan=False))


def load(mode):
    p = subprocess.run(
        [str(READER), str(Path(__file__).resolve()), mode],
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
    )
    records = [json.loads(line) for line in p.stdout.splitlines()]
    require(len(records) == 1791, "Scope")
    return records


async def predict(session, y, tail, bounds, audit):
    from m4_transfer import check
    from m4_weekly import cli

    data = {"forecast_history": y, "horizon": 30}
    if tail >= 21:
        data["period"] = 7
    results = {}
    costs = {}
    peak = 0
    for name, constraints in ranges(bounds).items():
        fields = (
            dict(data, scenario_bounds=constraints) if constraints is not None else data
        )
        req = {"capabilities": ["forecast"], "policy": POLICY, "inputs": fields}
        plan = await call(session, "preview", {"request": req})
        start = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        costs[name] = time.monotonic() - start
        if tail < 5:
            for reply in (plan, out):
                require(
                    reply["status"] == "error"
                    and reply["error"]["code"] == "insufficient_data"
                    and not reply["execution"]["steps"],
                    "Unsafe refusal",
                )
            continue
        require(
            plan["status"] == "preview" and not plan["execution"]["steps"], "Preview"
        )
        result = check(out)
        peak = max(peak, out["execution"]["peak_tree_rss_kib"])
        if name == "history":
            results[name] = result["forecast"]
            require("scenario" not in result, "Leakage")
            continue
        scenario = result["scenario"]
        require(
            scenario["verified"] is False
            and scenario["bounds"] == constraints
            and result["forecast"] == results["history"],
            "History changed",
        )
        results[name] = scenario["forecast"]
        if name == "neutral":
            require(results[name] == results["history"], "Neutrality")
        if audit and name == "supplied":
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {"instruction": prompt, "inputs": fields, "policy": POLICY},
                )
                require(check(other) == result, "ask parity")
            require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
    return {
        "predictions": results,
        "costs": costs,
        "peak": peak,
        "audit": audit and tail >= 5,
    }


def assess(records, targets):
    groups = defaultdict(list)
    for (key, row), (other, y) in zip(records, targets, strict=True):
        require(key == other, "Pairing")
        groups[key[0]].append((key[2], row["predictions"], y))
    output = {}
    for group, items in groups.items():
        losses = []
        refused = missing = 0
        for item, estimates, y in items:
            if not estimates:
                refused += 1
                continue
            if None in y:
                missing += 1
                continue
            losses.append(
                (
                    item,
                    {
                        m: fmean(
                            abs(x - v) for x, v in zip(y, estimates[m], strict=True)
                        )
                        for m in MODES
                    },
                )
            )
        output[group] = {
            "n": len(items),
            "refused": refused,
            "missing_targets": missing,
            "scored": len(losses),
            "mae": {
                m: fmean(v[m] for _, v in losses) if losses else None for m in MODES
            },
            "improvement": {
                m: paired((item, -v["history"], -v[m]) for item, v in losses)
                for m in MODES[1:]
            },
        }
    return output


async def run():
    require(
        not REFERENCE.exists(), "C03 v1 already evaluated. No repeat after scoring."
    )
    start = time.monotonic()
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=C03, prefix="review-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    tasks = load("inputs")
    path = folder / "predictions.jsonl"
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require("scenario_bounds" in caps["contracts"]["forecast"], "Discovery")
        with path.open("x") as stream:
            for i, (key, y, tail, bounds) in enumerate(tasks):
                begin = time.monotonic()
                row = await predict(session, y, tail, bounds, i % 100 == 0)
                row["elapsed"] = time.monotonic() - begin
                require(row["elapsed"] < pin["case_seconds"], "Cost")
                stream.write(json.dumps([key, row], allow_nan=False) + "\n")
    require(pin == receipt(), "Drift")
    sha = digest(path)
    (folder / "predictions.sha256").write_text(sha)
    targets = load("targets")
    require(sha == digest(path), "Seal")
    records = [json.loads(line) for line in path.read_text().splitlines()]
    costs = sorted(r["elapsed"] for _, r in records)
    audits = sum(r["audit"] for _, r in records)
    successes = sum(bool(r["predictions"]) for _, r in records)
    return {
        "receipt": pin,
        "sealed": sha,
        "groups": assess(records, targets),
        "traces": successes * 4 + audits * 3,
        "predicted": successes,
        "parity": audits,
        "models_loaded": 0,
        "generative_calls": 0,
        "p50": costs[len(costs) // 2],
        "p95": costs[math.ceil(0.95 * len(costs)) - 1],
        "case_max": max(costs),
        "peak_kib": max(r["peak"] for _, r in records),
        "seconds": {m: sum(r["costs"][m] for _, r in records) for m in MODES},
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1] in ("inputs", "targets"), "Mode")
        export(sys.argv[1] == "targets")
    else:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
