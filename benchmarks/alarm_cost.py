"""Sensitivity analysis on sealed Q02 alarms. Unit cost is one false alarm."""

import json
from pathlib import Path

import numpy as np
from check import HERE, LOCK, digest, require, verify

REPORT = HERE / "results/q02-online.json"
FILES = HERE / "nab-files.json"


def components(result):
    require(len(result["delay_s"]) == result["tp"], "Missing delays")
    require(result["events"] == result["tp"] + result["fn"], "Missing event")
    return [result["fp"], result["fn"], sum(result["delay_s"]) / 3600]


def sensitivity(rows):
    # The same series draws are used across detectors and price scenarios.
    draws = np.random.default_rng(20261218).integers(len(rows), size=(2000, len(rows)))
    parts = {
        method: np.array([components(row[method]) for row in rows])
        for method in rows[0]
    }
    result = {"series": len(rows), "components": {}, "scenarios": []}
    for method, matrix in parts.items():
        fp, fn, delay = matrix.sum(axis=0)
        result["components"][method] = {
            "false_alarms": int(fp),
            "missed": int(fn),
            "delay_hours": delay,
        }
    for missed in (10, 100, 500):
        for hour in (0, 1, 10):
            costs = {k: v @ [1, missed, hour] for k, v in parts.items()}
            delta = costs["online"] - costs["tukey"]
            result["scenarios"].append(
                {
                    "per_missed": missed,
                    "per_hour": hour,
                    "cost": {k: float(v.sum()) for k, v in costs.items()},
                    "online_minus_tukey": float(delta.sum()),
                    "paired_95": np.quantile(
                        delta[draws].sum(axis=1), [0.025, 0.975]
                    ).tolist()
                    if len(rows) > 1
                    else None,
                }
            )
    return result


def run():
    verify()
    data = json.loads(REPORT.read_text())
    inventory = json.loads(FILES.read_text())
    require(
        data["receipt"]["lock"] == LOCK
        and data["receipt"]["inventory"] == digest(FILES)
        and set(inventory) == set(data["series"]),
        "Different population",
    )
    return {
        "source": digest(REPORT),
        "evaluator": digest(Path(__file__)),
        **{
            split: sensitivity(
                [
                    data["series"][name]["results"]
                    for name in sorted(inventory)
                    if inventory[name]["split"] == split
                ]
            )
            for split in ("dev", "evaluation")
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
