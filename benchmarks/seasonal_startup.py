"""Separate first-call import overhead from repeated seasonal calculations."""

import json
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

MODES = ("rolling", "seasonal_single", "seasonal_pair")


def measure(mode):
    from model_pool_mcp.statistics import forecast

    data = {
        "values": [i * i % 17 for i in range(216)],
        "period": 12,
        "horizon": 6,
        "forecast_mode": mode,
    }
    elapsed = []
    for i in range(40):
        start = time.monotonic_ns()
        result = forecast(data)
        elapsed.append((time.monotonic_ns() - start) / 1e6)
        if i == 0:
            baseline = result
        elif baseline != result:
            raise ValueError("Unstable forecast")
    return {
        "first_ms": elapsed[0],
        "warm_ms": median(elapsed[1:]),
        "imports": [k for k in ("numpy", "mcp", "pydantic") if k in sys.modules],
        "forecast": baseline["forecast"],
    }


def run():
    from check import LOCK, digest, require, verify
    from disconnected_trial import network

    from model_pool_mcp.policy import fingerprint

    verify()
    network()
    groups = {k: [] for k in MODES}
    for i in range(6):
        order = MODES[i % 3 :] + MODES[: i % 3]
        for mode in order:
            proc = subprocess.run(
                [sys.executable, __file__, mode],
                timeout=30,
                check=True,
                capture_output=True,
                text=True,
            )
            groups[mode].append(json.loads(proc.stdout))
    summary = {}
    for k, rows in groups.items():
        require(
            all(
                r["forecast"] == rows[0]["forecast"]
                and r["imports"] == rows[0]["imports"]
                for r in rows
            ),
            "Drift",
        )
        summary[k] = {
            name: median(row[name] for row in rows) for name in ("first_ms", "warm_ms")
        }
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "scope": "Component diagnostic only. Six clean interpreters per mode in rotating order, same synthetic series, median of first calculations and of subsequent 39 medians. Excludes process launch and MCP.",
        "results": groups,
        "median": summary,
    }


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in MODES:
        print(json.dumps(measure(sys.argv[1])))
    else:
        print(json.dumps(run(), sort_keys=True, indent=2, allow_nan=False))
