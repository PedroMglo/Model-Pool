"""Local latency/RSS sample runner. Not a model-quality benchmark."""

import math
import platform
import resource
import sys
import time

import psutil

from .service import execute


def percentile(values, p):
    return sorted(values)[max(0, math.ceil(len(values) * p) - 1)]


def _cost(op):
    # Do not log a consumer's private query/index binding in a timing report.
    sample = {
        k: op[k]
        for k in (
            "capability",
            "elapsed_ms",
            "peak_worker_rss_kib",
            "peak_tree_rss_kib",
            "timings",
        )
    }
    sample["provenance"] = {k: v for k, v in op["provenance"].items() if k != "scope"}
    return sample


def benchmark(request, repeat):
    if type(repeat) is not int or not 1 <= repeat <= 30:
        raise ValueError("Expected 1 to 30 repetitions")
    samples = []
    for _ in range(repeat):
        start = time.monotonic_ns()
        result = execute(request)
        duration = time.monotonic_ns() - start
        usage = result["execution"]
        sample = {
            "wall_ms": round(duration / 1_000_000),
            "wall_ns": duration,
            "worker_tree_peak_kib": usage.get("peak_tree_rss_kib") or None,
            "models_loaded": usage["models_loaded"],
            "generative_calls": usage["generative_calls"],
            "steps_used": usage["steps_used"],
            "status": result["status"],
        }
        if result["status"] in ("ok", "partial"):
            sample["operations"] = [_cost(op) for op in result["operations"]]
        else:
            sample["error_code"] = result.get("error", {}).get("code", result["status"])
        samples.append(sample)
    successes = [s for s in samples if s["status"] == "ok"]
    times = [s["wall_ms"] for s in successes]
    ns = [s["wall_ns"] for s in successes]
    trees = [
        s["worker_tree_peak_kib"]
        for s in samples
        if s["worker_tree_peak_kib"] is not None
    ]
    caller = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peaks = [
        op["peak_worker_rss_kib"]
        for s in successes
        for op in s["operations"]
        if op["peak_worker_rss_kib"] is not None
    ]
    return {
        "schema_version": 1,
        "status": "ok" if len(successes) == repeat else "error",
        "host": {
            "platform": platform.system(),
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "logical_cpus": psutil.cpu_count(),
            "ram_mib": psutil.virtual_memory().total // 1048576,
        },
        "sample_count": repeat,
        "success_count": len(successes),
        "p50_wall_ms": percentile(times, 0.5) if times else None,
        "p95_wall_ms": percentile(times, 0.95) if times else None,
        "p50_wall_ns": percentile(ns, 0.5) if ns else None,
        "p95_wall_ns": percentile(ns, 0.95) if ns else None,
        "caller_lifetime_peak_kib": math.ceil(caller / 1024)
        if sys.platform == "darwin"
        else caller,
        "max_observed_worker_tree_kib": max(trees, default=None),
        "max_worker_rss_mib": round(max(peaks) / 1024, 2) if peaks else None,
        "samples": samples,
        "limitations": [
            "In-process operations have no worker. Missing worker peaks are null. Legacy operation tree peaks can be zero.",
            "Caller RSS is a process lifetime high-water mark including startup and all repetitions. It is not a request delta.",
            "Worker tree RSS is sampled every 80 ms, excludes the caller and may double count shared pages. Reported maxima need not coincide.",
            "Latency percentiles and max_worker_rss_mib cover successes. The observed tree maximum includes failed attempts with measurements.",
            "No VRAM or quality measurement; not a hard memory cap.",
        ],
    }
