"""Local latency/RSS sample runner. Not a model-quality benchmark."""
import math
import platform
import sys
import time
import psutil
from .service import execute

def percentile(values, p):
    return sorted(values)[max(0, math.ceil(len(values) * p) - 1)]

def benchmark(request, repeat):
    samples = []
    for _ in range(repeat):
        start = time.monotonic()
        result = execute(request)
        sample = {"wall_ms": round((time.monotonic() - start) * 1000),
                  "status": result["status"]}
        if result["status"] in ("ok","partial"):
            sample["operations"] = [{k: op[k] for k in ("capability", "elapsed_ms", "provenance", "peak_worker_rss_kib", "peak_tree_rss_kib", "timings")}
                                    for op in result["operations"]]
        else:
            sample["error_code"] = result["error"]["code"]
        samples.append(sample)
    successes = [s for s in samples if s["status"] == "ok"]
    times = [s["wall_ms"] for s in successes]
    peaks = [op["peak_worker_rss_kib"] for s in successes for op in s["operations"] if op["peak_worker_rss_kib"] is not None]
    return {"schema_version": 1, "status": "ok" if len(successes) == repeat else "error",
            "host": {"platform": platform.system(), "machine": platform.machine(), "python": sys.version.split()[0],
                     "logical_cpus": psutil.cpu_count(), "ram_mib": psutil.virtual_memory().total // 1048576},
            "sample_count": repeat, "success_count": len(successes),
            "p50_wall_ms": percentile(times, .5) if times else None,
            "p95_wall_ms": percentile(times, .95) if times else None,
            "max_worker_rss_mib": round(max(peaks) / 1024, 2) if peaks else None,
            "samples": samples,
            "limitations": ["Every run loads a new worker. Tree RSS sampled every 80 ms, excludes the caller and can count shared pages twice.",
                            "No VRAM or quality measurement; not a hard memory cap."]}
