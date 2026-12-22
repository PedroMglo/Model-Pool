"""Evaluate independent Q03 windows. Seal every series before scoring its source."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from itertools import islice
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tsb_channel_review as review
import tsb_signals as signals
from check import HERE, call, digest, require, server
from olm_review import cli
from tsb_inventory import DATA
from tsb_review import POLICY, robust
from tsb_transfer import ARMS, PROMPTS, checked

LIMITS = {**POLICY, "max_steps": 16}


def receipt(key):
    pin = signals.receipt(key)
    pin["helpers"]["tsb_signals.py"] = pin["adapter"]
    pin["helpers"]["olm_review.py"] = digest(HERE / "olm_review.py")
    pin.update(
        adapter=digest(Path(__file__)),
        policy=LIMITS,
        interfaces="Batch at most 16 windows and 32768 scalars per MCP request, one step per window. Preview and analyze all batches. PT, EN and CLI on first batch per series. Costs and latency per batch, no charge allocated to individual windows. No partial batches under 32 rows.",
    )
    return pin


def scores(out, mode, sizes):
    require(
        out["execution"]["steps_used"] == len(sizes)
        and out.get("result", {}).get("window_sizes") == sizes
        and out["evidence"][-1]["location"]["window_sizes"] == sizes
        and out["execution"]["peak_tree_rss_kib"] <= LIMITS["max_mib"] * 1024,
        "Window accounting",
    )
    return checked(out, mode, sum(sizes))


async def batch(client, windows, audit):
    durations = {}
    values = {}
    sizes = list(map(len, windows))
    require(min(sizes) >= 32, "Short window")
    start = time.monotonic()
    values["robust"] = [v for w in windows for v in robust(w).tolist()]
    durations["robust"] = time.monotonic() - start
    peak = 0
    checks = {}
    for mode in ARMS:
        inputs = {
            "anomaly_windows": [w.tolist() for w in windows],
            "anomaly_mode": mode,
        }
        req = {"capabilities": ["detect_anomalies"], "inputs": inputs, "policy": LIMITS}
        plan = await call(client, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["cost_review"]["required_steps"] == len(windows),
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        durations[mode] = time.monotonic() - start
        values[mode] = scores(out, mode, sizes)
        peak = max(peak, out["execution"]["peak_tree_rss_kib"])
        if audit:
            checks[mode] = []
            for q in PROMPTS:
                answer = await call(
                    client,
                    "ask",
                    {
                        "instruction": q,
                        "presentation": "diagnostic",
                        "inputs": inputs,
                        "policy": LIMITS,
                    },
                )
                checks[mode].append(scores(answer, mode, sizes) == values[mode])
            other = await asyncio.to_thread(cli, req)
            checks[mode].append(scores(other, mode, sizes) == values[mode])
    start = time.monotonic()
    values["agreement"] = [
        min(a / 0.1, b / 6)
        for a, b in zip(values["retrospective"], values["temporal"], strict=True)
    ]
    durations["agreement"] = time.monotonic() - start
    return {
        "values": values,
        "seconds": durations,
        "parity": checks,
        "peak_kib": peak,
        "sizes": sizes,
    }


async def predict(client, work, member, entry):
    before = time.monotonic()
    path = work / (entry["local"] + ".jsonl")
    stream = review.read(member, entry)
    batch_size = min(16, 32 // entry["channels"])
    with path.open("x", buffering=1) as f:
        for i in range(0, entry["rows"], 1024 * batch_size):
            data = np.array(
                [
                    [float(x) for x in row[:-1]]
                    for row in islice(stream, 1024 * batch_size)
                ]
            )
            require(
                data.shape
                == (min(entry["rows"] - i, 1024 * batch_size), entry["channels"])
                and np.isfinite(data).all()
                and np.abs(data).max() <= 1e9,
                "Input",
            )
            windows = [data[j : j + 1024] for j in range(0, len(data), 1024)]
            result = await batch(client, windows, i == 0)
            elapsed = time.monotonic() - before
            require(elapsed < review.CASE_SECONDS, "Case")
            # The frozen metric reads one row per window. The first carries
            # the entire batch duration, which is summed exactly once.
            for j, size in enumerate(result["sizes"]):
                offset = j * 1024
                row = {
                    "values": {
                        k: v[offset : offset + size]
                        for k, v in result["values"].items()
                    },
                    "seconds": result["seconds"]
                    if j == 0
                    else dict.fromkeys(result["seconds"], 0),
                    "batch_start": j == 0,
                    "parity": result["parity"] if j == 0 else {},
                    "peak_kib": result["peak_kib"],
                    "elapsed": elapsed,
                    "scaled": 0,
                }
                f.write(json.dumps(row, allow_nan=False) + "\n")
        require(next(stream, None) is None, "Trailing records")
    print(entry["local"], file=sys.stderr, flush=True)
    return digest(path)


def setup(key):
    info = json.loads(signals.manifest(key).read_text())
    files = info["files"]
    members = {m.filename: m for m, _ in signals.ranges(key)}
    require(files.keys() == members.keys(), "Manifest")
    return DATA / key, files, members


async def run(key):
    work, files, members = setup(key)
    work.mkdir()
    pin = receipt(key)
    (work / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    hashes = {}
    async with server() as (client, _):
        caps = await call(client, "capabilities", {})
        require("anomaly_windows" in caps["contracts"]["detect_anomalies"], "Discovery")
        for name, entry in sorted(files.items(), key=lambda x: (x[1]["rows"], x[0])):
            hashes[name] = await predict(client, work, members[name], entry)
    require(receipt(key) == pin, "Drift")
    (work / "sealed.json").write_text(json.dumps(hashes, sort_keys=True))


def score(key):
    work, files, members = setup(key)
    pin = json.loads((work / "receipt.json").read_text())
    with (
        patch.object(review, "WORK", work),
        patch.object(review, "receipt", lambda: receipt(key)),
    ):
        report = review.score(files, members, pin)
    for name, row in report["series"].items():
        with (work / (files[name]["local"] + ".jsonl")).open() as f:
            batches = [r["seconds"] for r in map(json.loads, f) if r["batch_start"]]
        row["batches"] = len(batches)
        for mode in ARMS:
            samples = [b[mode] for b in batches]
            ordered = sorted(samples)
            row["latency"][mode] = {
                "first": samples[0],
                "p50": ordered[len(samples) // 2],
                "p95": ordered[math.ceil(0.95 * len(samples)) - 1],
            }
    return report


if __name__ == "__main__":
    task, name = sys.argv[1:]
    require(name in signals.COUNTS, "Source")
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        if task == "predict":
            asyncio.run(run(name))
        else:
            require(task == "score", "Mode")
            print(json.dumps(score(name), indent=2, allow_nan=False))
