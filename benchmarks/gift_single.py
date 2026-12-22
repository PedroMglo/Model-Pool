"""Q05 single-series configurations. Extract only the requested side of each origin."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from gift_inventory import DATA

INDEX = HERE / "gift-files.json"
PARTS = HERE / "gift-partitions.json"
PERIOD = {"M": 12, "D": 7, "W": 52}
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 1024, "max_steps": 1}
PROMPTS = ["Prevê os próximos valores", "Forecast the next values"]
CASE = 600


def origins(targets):
    from gift_partitions import batches

    parts = json.loads(PARTS.read_text())
    spec = json.loads(INDEX.read_text())
    for key, meta in parts["partitions"].items():
        if meta["series"] != 1:
            continue
        entry = spec["entries"][key]
        require(not entry["overlap"], "Known overlap")
        (series,) = [s.as_py() for b in batches(entry) for s in b.column("target")]
        h = entry["horizon"]
        require(len(series) == meta["min"], "Changed history")
        for step in range(meta["windows"], 0, -1):
            start = len(series) - h * step
            yield [key, step, series[start : start + h] if targets else series[:start]]


def load(mode):
    p = subprocess.run(
        [str(DATA / "reader/bin/python"), str(Path(__file__).resolve()), mode],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return {(key, i): values for key, i, values in json.loads(p.stdout)}


def receipt():
    from model_pool_mcp.policy import fingerprint

    verify()
    meta = json.loads(PARTS.read_text())
    require(
        meta["inventory"] == digest(INDEX)
        and meta["reader"] == digest(HERE / "gift_partitions.py"),
        "inventory",
    )
    require(
        json.loads(INDEX.read_text())["adapter"] == digest(HERE / "gift_inventory.py"),
        "manifest",
    )
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "parts": digest(PARTS),
        "helpers": {
            name: digest(HERE / name)
            for name in ("check.py", "m4_weekly.py", "m4_transfer.py")
        },
        "scope": "all eligible single-series configurations",
        "policy": POLICY,
        "case_seconds": CASE,
        "prompts": PROMPTS,
        "periods": PERIOD,
        "scale_lags": {"D": 1, "W": 1, "M": 12},
        "modes": [
            "rolling",
            "local",
            "phase where available",
            "phase_peak where available",
        ],
        "primary": "rolling MASE, mean per configuration then macro by domain. Same population for comparisons.",
        "exclusions": "missing or nonfinite history, no imputation. Missing target and zero scale reported separately.",
        "interfaces": "analyze all tested modes, ask PT/EN and CLI parity for rolling on every origin",
    }


async def predict(session, key, history):
    from m4_transfer import check
    from m4_weekly import cli

    from model_pool_mcp.statistics import forecast

    started = time.monotonic()
    spec = json.loads(INDEX.read_text())["entries"][key]
    freq = key.split("/")[1]
    h, p = spec["horizon"], PERIOD[freq]
    lag = 12 if freq == "M" else 1
    if not all(v is not None and math.isfinite(v) for v in history):
        return {"error": "history"}
    scale = fmean(abs(x - y) for x, y in zip(history[lag:], history))
    x = history[-1024:]
    base = {"values": x, "horizon": h, "period": p}
    models = ["rolling", "local"]
    if h <= p and len(x) >= 6 * p:
        models.extend(["phase", "phase_peak"])
    predictions = {
        "persistence": [x[-1]] * h,
        "seasonal": [x[-p + i % p] for i in range(h)],
    }
    widths = {}
    cost = {}
    peak = 0
    for mode in models:
        inputs = dict(base, forecast_mode=mode)
        req = {"capabilities": ["forecast"], "inputs": inputs, "policy": POLICY}
        preview = await call(session, "preview", {"request": req})
        require(
            preview["status"] == "preview" and not preview["execution"]["steps"],
            "preview",
        )
        t = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        result = check(out)
        cost[mode] = time.monotonic() - t
        peak = max(peak, out["execution"]["peak_tree_rss_kib"])
        predictions[mode] = result["forecast"]
        widths[mode] = result["empirical_band"]
        if mode == "rolling":
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {"instruction": prompt, "inputs": inputs, "policy": POLICY},
                )
                require(check(other) == result, "ask parity")
            require(check(await asyncio.to_thread(cli, req)) == result, "cli parity")
    component_start = time.monotonic()
    control = forecast(base, research=True)
    require(control["forecast"] == predictions["rolling"], "control")
    for member, individual in control["candidates"].items():
        predictions["single_" + member] = individual
        predictions["without_" + member] = forecast(base, omit=(member,))["forecast"]
    require(predictions["local"] == predictions["without_linear_trend"], "local parity")
    components = time.monotonic() - component_start
    total = time.monotonic() - started
    require(total < CASE, "case cost")
    return {
        "scale": scale,
        "predictions": predictions,
        "bands": widths,
        "cost": cost,
        "peak": peak,
        "components": components,
        "total": total,
    }


def summarize(rows, targets):
    spec = json.loads(INDEX.read_text())["entries"]
    groups = {}
    for key, i, row in rows:
        part = groups.setdefault(
            key,
            {
                "origins": 0,
                "missing_history": 0,
                "missing_target": 0,
                "zero_scale": 0,
                "domain": spec[key]["domain"],
                "methods": {},
            },
        )
        part["origins"] += 1
        if row.get("error"):
            part["missing_history"] += 1
            continue
        y = targets[key, i]
        if not all(v is not None and math.isfinite(v) for v in y):
            part["missing_target"] += 1
            continue
        if row["scale"] == 0:
            part["zero_scale"] += 1
        for name, est in row["predictions"].items():
            stats = part["methods"].setdefault(
                name, {"errors": [], "scaled": [], "coverage": []}
            )
            errors = [abs(a - b) for a, b in zip(est, y, strict=True)]
            stats["errors"].append(errors)
            if row["scale"] > 0:
                stats["scaled"].append(fmean(errors) / row["scale"])
            if name in row["bands"]:
                stats["coverage"].extend(
                    lo <= v <= hi
                    for (lo, hi), v in zip(row["bands"][name], y, strict=True)
                )
    for part in groups.values():
        for name, s in part["methods"].items():
            part["methods"][name] = {
                "n": len(s["errors"]),
                "mase": fmean(s["scaled"]) if s["scaled"] else None,
                "mae_by_lead": list(map(fmean, zip(*s["errors"], strict=True))),
                "coverage": fmean(s["coverage"]) if s["coverage"] else None,
            }
    domains = {}
    for domain in sorted({p["domain"] for p in groups.values()}):
        selected = [
            p["methods"]
            for p in groups.values()
            if p["domain"] == domain and p["methods"]
        ]
        common = (
            set.intersection(*(set(methods) for methods in selected))
            if selected
            else set()
        )
        domains[domain] = {
            name: fmean(m[name]["mase"] for m in selected)
            for name in sorted(common)
            if all(m[name]["mase"] is not None for m in selected)
        }
    return {"groups": groups, "macro": domains}


async def run():
    t = time.monotonic()
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="single-"))
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    history = load("history")
    rows = []
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require("forecast" in caps["contracts"], "discover")
        for (key, i), y in history.items():
            rows.append([key, i, await predict(session, key, y)])
    require(pin == receipt(), "changed")
    raw = folder / "predictions.json"
    raw.write_text(json.dumps(rows, sort_keys=True, allow_nan=False))
    seal = digest(raw)
    (folder / "seal").write_text(seal)
    require(digest(raw) == seal, "seal")
    truth = load("targets")
    require(set(history) == set(truth), "population")
    results = summarize(json.loads(raw.read_text()), truth)
    success = [row for _, _, row in rows if "cost" in row]
    return {
        "receipt": pin,
        "sealed": seal,
        **results,
        "parity": len(success),
        "traces": sum(len(r["cost"]) + 3 for r in success),
        "seconds": {
            name: sum(row["cost"].get(name, 0) for row in success)
            for name in ("rolling", "local", "phase", "phase_peak")
        },
        "component_seconds": sum(r["components"] for r in success),
        "peak_kib": max(r["peak"] for r in success),
        "case_max": max(r["total"] for r in success),
        "wall_seconds": time.monotonic() - t,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1] in ("history", "targets"), "selector")
        print(json.dumps(list(origins(sys.argv[1] == "targets"))))
    else:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
