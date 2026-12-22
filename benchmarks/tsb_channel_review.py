"""Q03. Pre-register channel groups and seal predictions before invoking evaluation."""

import asyncio
import hashlib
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
from check import HERE, LOCK, call, digest, require, server, verify
from m4_weekly import cli
from tsb_channels import MANIFEST, payload, ranges, records
from tsb_inventory import DATA, EVALUATOR, INDEX
from tsb_review import METRIC, POLICY, robust
from tsb_score import evaluate, load_metric
from tsb_transfer import ARMS, METHODS, PROMPTS, aggregate, checked

WORK = DATA / "channels"
CASE_SECONDS = 3600


def receipt():
    from model_pool_mcp.policy import fingerprint

    verify()
    info = json.loads(MANIFEST.read_text())
    require(
        info["base"] == digest(INDEX)
        and info["protocol"] == LOCK
        and info["adapter"] == digest(HERE / "tsb_channels.py")
        and digest(DATA / "basic_metrics.py") == EVALUATOR,
        "Source",
    )
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "inventory": digest(MANIFEST),
        "metric": METRIC,
        "metric_sha256": EVALUATOR,
        "policy": POLICY,
        "case_seconds": CASE_SECONDS,
        "prompts": PROMPTS,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "tsb_channels.py",
                "tsb_inventory.py",
                "tsb_review.py",
                "tsb_transfer.py",
                "tsb_score.py",
                "m4_weekly.py",
            )
        },
        "scope": "All channel manifest series, official splits, 1024 consecutive rows. Exathlon and CATSv2 can share other representations. No independence assumed across channels or series from the same source.",
        "inputs": "Any channel exceeding 1e9 in absolute value within a window is divided by a power of two until in range. Same input for all methods. No labels or tuning.",
        "interfaces": "MCP preview and analyze both modes on each block. PT, EN and CLI parity first window. Missing short block scores neutral.",
        "fusion": "Evaluator minimum of negative isolation score / 0.1 and negative temporal score / 6. Robust reference maximum absolute MAD deviation. Alert above 0 for detectors and fusion or 3 for reference.",
    }


def read(member, entry):
    raw = payload(member, entry)
    require(hashlib.sha256(raw).hexdigest() == entry["sha256"], "Payload")
    channels, stream = records(raw)
    require(channels == entry["channels"], "Width")
    return stream


def scale(window):
    """Fixed binary rescaling per channel, preserving zero and order."""
    high = np.max(np.abs(window), axis=0)
    factors = np.ones(window.shape[1])
    require(np.isfinite(high).all(), "Nonfinite feature")
    while np.any(high / factors > 1e9):
        factors[high / factors > 1e9] *= 2
    return window / factors, int((factors > 1).sum())


async def block(session, window, audit):
    window, changed = scale(window)
    scores = {}
    durations = {}
    peak = 0
    checks = {}
    start = time.monotonic()
    scores["robust"] = robust(window).tolist()
    durations["robust"] = time.monotonic() - start
    for mode in ARMS:
        inputs = {"matrix": window.tolist(), "anomaly_mode": mode}
        req = {"capabilities": ["detect_anomalies"], "inputs": inputs, "policy": POLICY}
        plan = await call(session, "preview", {"request": req})
        require(not plan["execution"]["steps"], "Preview")
        before = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        durations[mode] = time.monotonic() - before
        if len(window) < (32 if mode == "temporal" else 10):
            require(
                out["status"] == "error" and out["error"]["code"] == "invalid_input",
                "Short block",
            )
            scores[mode] = [0.0] * len(window)
            continue
        require(plan["status"] == "preview", "Plan")
        scores[mode] = checked(out, mode, len(window))
        peak = max(peak, out["execution"]["peak_tree_rss_kib"])
        if audit:
            checks[mode] = []
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {
                        "inputs": inputs,
                        "policy": POLICY,
                        "instruction": prompt,
                        "presentation": "diagnostic",
                    },
                )
                checks[mode].append(checked(other, mode, len(window)) == scores[mode])
            other = await asyncio.to_thread(cli, req)
            checks[mode].append(checked(other, mode, len(window)) == scores[mode])
    start = time.monotonic()
    scores["agreement"] = [
        min(a / 0.1, b / 6)
        for a, b in zip(scores["retrospective"], scores["temporal"], strict=True)
    ]
    durations["agreement"] = time.monotonic() - start
    return {
        "values": scores,
        "scaled": changed,
        "peak_kib": peak,
        "seconds": durations,
        "parity": checks,
    }


async def predict(session, key, member, entry):
    before = time.monotonic()
    stream = read(member, entry)
    path = WORK / (entry["local"] + ".jsonl")
    with path.open("x", buffering=1) as f:
        for i in range(0, entry["rows"], 1024):
            window = np.array(
                [[float(x) for x in row[:-1]] for row in islice(stream, 1024)]
            )
            require(
                window.shape == (min(1024, entry["rows"] - i), entry["channels"]),
                "Shape",
            )
            result = await block(session, window, i == 0)
            result["elapsed"] = time.monotonic() - before
            require(result["elapsed"] < CASE_SECONDS, "Deadline")
            f.write(json.dumps(result, allow_nan=False) + "\n")
        require(next(stream, None) is None, "Trailing records")
    print(entry["local"], file=sys.stderr, flush=True)
    return key, digest(path)


def score(files, members, pin):
    seal = WORK / "sealed.json"
    hashes = json.loads(seal.read_text())
    require(set(files) == set(hashes) and receipt() == pin, "Seal")
    metric = load_metric()
    series = {}
    for key, entry in files.items():
        path = WORK / (entry["local"] + ".jsonl")
        require(digest(path) == hashes[key], "Predictions")
        with path.open() as f:
            windows = list(map(json.loads, f))
        labels = np.array([float(row[-1]) for row in read(members[key], entry)])
        require(len(labels) == entry["rows"] and set(labels) == {0, 1}, "Labels")
        require(len(windows) == math.ceil(len(labels) / 1024), "Window count")
        timings = {}
        measures = {}
        for m in METHODS:
            values = np.array([s for w in windows for s in w["values"][m]])
            measures[m] = evaluate(
                labels.astype(int), values, values > (3 if m == "robust" else 0), metric
            )
            timings[m] = sum(w["seconds"][m] for w in windows)
        timings["agreement"] += timings["temporal"] + timings["retrospective"]
        series[key] = {
            "source": entry["source"],
            "split": entry["split"],
            "kind": entry["kind"],
            "n": len(labels),
            "channels": entry["channels"],
            "missing": sum(
                len(w["values"]["temporal"])
                for w in windows
                if len(w["values"]["temporal"]) < 32
            ),
            "scaled_channels": sum(w["scaled"] for w in windows),
            "metrics": measures,
            "seconds": timings,
            "windows": len(windows),
            "parity": windows[0]["parity"],
            "elapsed": windows[-1]["elapsed"],
            "peak_kib": max(w["peak_kib"] for w in windows),
            "latency": {},
        }
        for mode in ARMS:
            samples = [w["seconds"][mode] for w in windows]
            ordered = sorted(samples)
            series[key]["latency"][mode] = {
                "first": samples[0],
                "p50": ordered[len(samples) // 2],
                "p95": ordered[math.ceil(0.95 * len(samples)) - 1],
            }
    groups = {}
    for row in series.values():
        group = "/".join(row[k] for k in ("source", "kind", "split"))
        groups.setdefault(group, []).append(row)
    return {
        "receipt": pin,
        "sealed": digest(seal),
        "series": series,
        "groups": {k: aggregate(v) for k, v in groups.items()},
    }


async def run():
    pin = receipt()
    info = json.loads(MANIFEST.read_text())
    files = info["files"]
    members = {m.filename: m for m, _ in ranges()}
    require(members.keys() == files.keys(), "Sources")
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    hashes = {}
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require("detect_anomalies" in caps["contracts"], "Discovery")
        for key, entry in sorted(files.items(), key=lambda x: (x[1]["rows"], x[0])):
            k, sha = await predict(session, key, members[key], entry)
            hashes[k] = sha
    require(receipt() == pin, "Drift")
    (WORK / "sealed.json").write_text(json.dumps(hashes, sort_keys=True))
    return score(files, members, pin)


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
