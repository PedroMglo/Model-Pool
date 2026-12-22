"""One independent, weight-free stdio server per CPU worker. Seal alerts before scoring."""

import argparse
import asyncio
import csv
import hashlib
import itertools
import json
import math
import os
import statistics
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from nab_dev import DATA, load, robust, score, suppress

FILES = HERE / "nab-files.json"
METHODS = ("tukey", "mad", "spike", "shift", "online")


def read_series(key, spec):
    path = DATA / ("latency.csv" if spec["split"] == "dev" else key)
    require(digest(path) == spec["sha256"], key)
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda row: row["timestamp"])  # Stable on repeated wall times.
    times = [datetime.fromisoformat(r["timestamp"]) for r in rows]
    values = [float(r["value"]) for r in rows]
    require(
        len(times) == spec["count"]
        and all(map(math.isfinite, values))
        and all(a <= b for a, b in itertools.pairwise(times)),
        key,
    )
    return times, values


async def observe(batch, warm, cooldown):
    from model_pool_mcp.native import anomalies

    outputs = {}
    async with server() as (session, version):
        for key, spec in batch:
            _, values = read_series(key, spec)
            flags = {name: [] for name in METHODS}
            ms = []
            for i in range(warm, len(values)):
                sample = values[i - warm : i + 1]
                before = time.monotonic()
                response = await call(
                    session,
                    "analyze",
                    {
                        "request": {
                            "schema_version": 1,
                            "capabilities": ["anomalies"],
                            "inputs": {"values": sample, "anomaly_mode": "latest"},
                            "policy": {
                                "max_steps": 1,
                                "max_seconds": 30,
                                "max_mib": 1024,
                                "max_threads": 1,
                            },
                        }
                    },
                )
                ms.append((time.monotonic() - before) * 1000)
                execution = response["execution"]
                require(
                    response["status"] == "ok"
                    and execution["steps"] == ["anomalies"]
                    and execution["models_loaded"]
                    == execution["generative_calls"]
                    == 0,
                    f"{key} {i}",
                )
                (op,) = response["operations"]
                out = op["result"]
                require(
                    op["evidence_id"]
                    and out["target_record"] == len(sample)
                    and out["method"] == "robust_online_v1",
                    key,
                )
                flags["online"].append(bool(out["anomalies"]))
                flags["spike"].append(out["signals"]["spike"])
                flags["shift"].append(out["signals"]["persistent_shift"])
                flags["mad"].append(robust(sample[:-1], sample[-1]))
                bounds = anomalies(sample, range(len(sample)))["bounds"]
                flags["tukey"].append(not bounds[0] <= sample[-1] <= bounds[1])
            outputs[key] = {
                "protocol": version,
                "revision": op["provenance"]["revision"],
                "calls": len(ms),
                "p50_ms": statistics.median(ms),
                "p95_ms": statistics.quantiles(ms, n=100, method="inclusive")[94],
                "alerts": {k: suppress(v, cooldown) for k, v in flags.items()},
            }
    return outputs


def worker(args):
    with (
        tempfile.TemporaryDirectory() as root,
        patch.dict(os.environ, MODEL_POOL_HOME=root),
    ):
        return asyncio.run(observe(*args))


def aggregate(rows, keys):
    total = {}
    for method in METHODS:
        scores = [rows[k]["results"][method] for k in keys]
        tp, fp, fn = (sum(s[c] for s in scores) for c in ("tp", "fp", "fn"))
        delays = [d for s in scores for d in s["delay_s"]]
        total[method] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
            "median_delay_s": statistics.median(delays) if delays else None,
            "false_per_day": fp / sum(rows[k]["days"] for k in keys),
        }
    return total


def run(jobs):
    verify()
    spec, _, _ = load()
    warm = spec["warmup"]
    catalog = json.loads(FILES.read_text())
    require(
        len(catalog) == 24 and len({r["sha256"] for r in catalog.values()}) == 24,
        "Inventory",
    )
    groups = [[] for _ in range(jobs)]
    for key, entry in sorted(catalog.items(), key=lambda row: -row[1]["count"]):
        read_series(key, entry)
        min(groups, key=lambda g: sum(item["count"] for _, item in g)).append(
            (key, entry)
        )
    from model_pool_mcp.policy import fingerprint

    receipt = {
        "engine": fingerprint(),
        "evaluator": digest(Path(__file__)),
        "reference": digest(HERE / "nab_dev.py"),
        "inventory": digest(FILES),
        "lock": LOCK,
        "workers": jobs,
    }
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        batches = pool.map(
            worker, [(group, warm, spec["cooldown"]) for group in groups]
        )
        runs = {k: v for batch in batches for k, v in batch.items()}
    seals = {k: row["alerts"] for k, row in runs.items()}
    receipt["alerts_sha256"] = hashlib.sha256(
        json.dumps(seals, sort_keys=True).encode()
    ).hexdigest()
    (DATA / (receipt["alerts_sha256"] + ".json")).write_text(
        json.dumps(seals, sort_keys=True)
    )
    require(
        digest(DATA / "windows.json") == spec["files"]["windows.json"]["sha256"],
        "labels",
    )
    labels = json.loads((DATA / "windows.json").read_text())
    for key, row in runs.items():
        times = read_series(key, catalog[key])[0][warm:]
        step = statistics.median(
            (b - a).total_seconds() for a, b in itertools.pairwise(times)
        )
        row["days"] = ((times[-1] - times[0]).total_seconds() + step) / 86400
        windows = [
            (datetime.fromisoformat(a), datetime.fromisoformat(b))
            for a, b in labels[key]
        ]
        row["results"] = {}
        for name, indices in row.pop("alerts").items():
            stats = score(times, windows, indices)
            stats["false_per_day"] = stats["fp"] / row["days"]
            row["results"][name] = stats
    return {
        "receipt": receipt,
        "calls": sum(r["calls"] for r in runs.values()),
        "summary": {
            s: aggregate(runs, [k for k, r in catalog.items() if r["split"] == s])
            for s in ("dev", "evaluation")
        },
        "series": runs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=1)
    print(json.dumps(run(parser.parse_args().jobs), indent=2, sort_keys=True))
