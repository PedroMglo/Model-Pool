"""Recover latency quantiles for the 56 scored requests per arm and source."""

import json
import math
from statistics import median

import horizon_score
import horizon_trial as trial
from check import digest, require


def audit():
    data = horizon_score.score()
    require(data == json.loads(horizon_score.RESULT.read_text()), "Replay mismatch")
    log = (trial.ROOT / "server.log").read_text()
    require(
        not any(k in log for k in ("horizon_marker_3182", str(trial.ROOT))),
        "Log disclosure",
    )
    resources = {}
    for name, r in data["results"].items():
        rows = json.loads((trial.ROOT / f"{name}-predictions.json").read_text())[24:]
        resources[name] = {}
        for mode in trial.MODES:
            values = sorted(row["results"][mode]["seconds"] for row in rows)
            total = math.fsum(values)
            require(
                total == r["methods"][mode]["seconds"] and len(values) == 56,
                "Cost mismatch",
            )
            resources[name][mode] = {
                "p50_ms": median(values) * 1000,
                "p95_ms": values[math.ceil(0.95 * len(values)) - 1] * 1000,
            }
    return {
        "report": digest(horizon_score.RESULT),
        "adapter": digest(trial.HERE / "horizon_cost.py"),
        "resources": resources,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True, allow_nan=False))
