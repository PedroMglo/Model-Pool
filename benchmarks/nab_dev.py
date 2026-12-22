"""Offline Q02 development run over stdio. No network or test data selection."""

import asyncio
import csv
import hashlib
import itertools
import json
import math
import resource
import statistics
import time
from datetime import datetime
from pathlib import Path

from check import HERE, LOCK, VERSION, call, digest, require, server, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/Q02"


def load():
    verify()
    spec = json.loads((VERSION / "q02.json").read_text())
    for name, info in spec["files"].items():
        require(
            digest(DATA / name) == info["sha256"],
            f"Dados em falta ou alterados em {name}",
        )
    with (DATA / "latency.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    times = [datetime.fromisoformat(r["timestamp"]) for r in rows]
    values = [float(r["value"]) for r in rows]
    require(
        len(times) == spec["observations"] and all(map(math.isfinite, values)),
        "Série inválida",
    )
    require(
        all(a <= b for a, b in itertools.pairwise(times)),
        "Instantes fora de ordem",
    )
    return spec, times, values


def robust(history, point):
    center = statistics.median(history)
    mad = statistics.median(abs(x - center) for x in history)
    return abs(point - center) > 3 * 1.4826 * mad


def suppress(flags, cooldown):
    emitted = []
    for i, flag in enumerate(flags):
        if flag and (not emitted or i - emitted[-1] > cooldown):
            emitted.append(i)
    return emitted


def score(times, windows, indices):
    alerts = [times[i] for i in indices]
    delays = []
    repeats = 0
    fp = len(alerts)
    active = [
        (max(a, times[0]), min(b, times[-1]))
        for a, b in windows
        if b >= times[0] and a <= times[-1]
    ]
    require(
        all(a <= b for a, b in active)
        and all(b < c for (_, b), (c, _) in itertools.pairwise(active)),
        "Janelas sobrepostas",
    )
    for a, b in active:
        hits = [t for t in alerts if a <= t <= b]
        if hits:
            delays.append((hits[0] - a).total_seconds())
            fp -= len(hits)
            repeats += len(hits) - 1
    tp = len(delays)
    fn = len(active) - tp
    denom = 2 * tp + fp + fn
    return {
        "events": len(active),
        "alerts": len(alerts),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "repeats": repeats,
        "f1": 2 * tp / denom if denom else None,
        "delay_s": delays,
        "false_per_day": fp * 86400 / ((times[-1] - times[0]).total_seconds() + 300),
    }


async def run():
    from model_pool_mcp import __version__

    spec, times, values = load()
    warm = spec["warmup"]
    flags = {"mcp": [], "mad": []}
    elapsed = []
    async with server() as (session, version):
        for i in range(warm, len(values)):
            history = values[i - warm : i]
            flags["mad"].append(robust(history, values[i]))
            request = {
                "schema_version": 1,
                "capabilities": ["anomalies"],
                "inputs": {"values": history + [values[i]]},
            }
            start = time.perf_counter()
            response = await call(session, "analyze", {"request": request})
            elapsed.append(1000 * (time.perf_counter() - start))
            require(response["status"] == "ok", f"Falha no instante {i}")
            execution = response["execution"]
            require(
                execution["steps"] == ["anomalies"]
                and execution["models_loaded"] == execution["generative_calls"] == 0,
                "Operação inesperada",
            )
            (op,) = response["operations"]
            require(
                op["capability"] == "anomalies"
                and op["result"]["count"] == warm + 1
                and op["evidence_id"]
                and op["provenance"]["revision"] == __version__,
                "Resultado sem origem",
            )
            flags["mcp"].append(
                any(r["record"] == warm + 1 for r in op["result"]["anomalies"])
            )
    emitted = {k: suppress(v, spec["cooldown"]) for k, v in flags.items()}
    predictions = json.dumps(emitted, sort_keys=True).encode()
    seal = hashlib.sha256(predictions).hexdigest()
    key = spec["files"]["latency.csv"]["path"].removeprefix("data/")
    labels = json.loads((DATA / "windows.json").read_text())[key]
    windows = [
        (datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in labels
    ]
    quantiles = statistics.quantiles(elapsed, n=100, method="inclusive")
    return {
        "id": "Q02",
        "split": "dev",
        "series": key,
        "lock": LOCK,
        "engine": __version__,
        "protocol": version,
        "evaluator": digest(Path(__file__)),
        "observations": len(times),
        "repeated_times": len(times) - len(set(times)),
        "irregular_intervals": sum(
            (b - a).total_seconds() != 300 for a, b in itertools.pairwise(times)
        ),
        "warmup": warm,
        "calls": len(elapsed),
        "models_loaded": 0,
        "generative_calls": 0,
        "client_p50_ms": quantiles[49],
        "client_p95_ms": quantiles[94],
        "child_maxrss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "alerts_sha256": seal,
        "results": {k: score(times[warm:], windows, v) for k, v in emitted.items()},
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
