"""Reconcile per-source counts and paired 95% bootstrap intervals, never resample windows."""

import json
from pathlib import Path

import numpy as np
from check import HERE, LOCK, digest, require, verify


def interval(rows, metric, candidate, baseline):
    rng = np.random.default_rng(20261218)
    indices = rng.integers(len(rows), size=(2000, len(rows)))

    def samples(name):
        counts = np.array([[row[name][k] for k in ("tp", "fp", "fn")] for row in rows])
        tp, fp, fn = counts[indices].sum(axis=1).T
        denom = 2 * tp + fp + fn
        if metric == "f1":
            return np.divide(
                2 * tp, denom, where=denom > 0, out=np.full(len(tp), np.nan)
            )
        return np.array([row[name][metric] for row in rows])[indices].mean(axis=1)

    delta = samples(candidate) - samples(baseline)
    return np.nanquantile(delta, [0.025, 0.975]).tolist()


def summary():
    verify()
    reports = {}
    for split in ("dev", "evaluation"):
        path = HERE.parent / "artifacts/benchmarks/v1/Q01" / (split + "-final.json")
        data = json.loads(path.read_text())
        require(
            data["receipt"]["lock"] == LOCK
            and data["receipt"]["evaluator"] == digest(HERE / "phase_review.py"),
            "Receipt mismatch",
        )
        inventory = json.loads((HERE / "uci-files.json").read_text())["splits"][split][
            "clients"
        ]
        reports[split] = data
        clients = data.pop("by_client")
        require(set(clients) == set(inventory), "Client omission")
        rows = [r["metrics"] for r in clients.values() if "metrics" in r]
        require(
            len(rows) == data["eligible"] and data["origins"] == 1460 * len(rows),
            "Missing origin",
        )
        data["raw_sha256"] = digest(path)
        data["excluded_no_calibration"] = [
            k for k, r in clients.items() if "excluded" in r
        ]
        data["stdio_calls"] = len(rows) * 3
        data["peak_band_coverage"] = float(
            np.mean([r["peak_coverage"] for r in clients.values() if "metrics" in r])
        )
        data["phase_peak_minus_baseline_95"] = {
            baseline: {
                m: interval(rows, m, "phase_peak", baseline)
                for m in ("f1", "peak_mae", "mae")
            }
            for baseline in ("seasonal_naive", "analog", "level_transfer", "phase")
        }
    require(
        reports["dev"]["receipt"] == reports["evaluation"]["receipt"], "Engine changed"
    )
    nab = json.loads((HERE / "results/q02-online.json").read_text())
    inventory = json.loads((HERE / "nab-files.json").read_text())
    require(set(inventory) == set(nab["series"]), "Missing series")
    groups = [
        entry["results"]
        for k, entry in nab["series"].items()
        if inventory[k]["split"] == "evaluation"
    ]
    reports["nab_online_minus_baseline_f1_95"] = {
        method: interval(groups, "f1", "online", method)
        for method in ("tukey", "mad", "shift", "spike")
    }
    reports["summary_sha256"] = digest(Path(__file__))
    return reports


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2))
