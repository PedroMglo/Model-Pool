"""Retrospective component check on the two known energy sources."""

import json
import math
from collections import Counter
from pathlib import Path

import energy_audit as scalar
import energy_transfer as trial
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.contracts import Inputs
from model_pool_mcp.graph import validate
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.statistics import forecast


def reference(window, cap):
    """Only historical outcomes enter the scores. The last row is unresolved."""
    errors = {name: [] for name in scalar.RULES}
    for i, (_, _, _, actual) in enumerate(window[:-1]):
        for key, (hits, total) in scalar.frequencies(window, i, cap).items():
            wrong = total - hits if actual > cap else hits
            errors[key].append((wrong * wrong) / (total * total))
    return {key: math.fsum(v) / len(v) for key, v in errors.items()}


def evaluate(source, grid, hashes):
    results = {
        p: Counter(tp=0, fp=0, tn=0, fn=0, recovered=0, lost=0, changed=0)
        for p in scalar.PRICES
    }
    counts = Counter(cases=0, score_checks=0, old_reversals=0, reversals=0)
    methods = Counter()
    deviation = 0.0
    for name in trial.SOURCES[source]["series"]:
        seq = grid[name]
        cap = trial.threshold(seq)
        history = scalar.point_estimates(seq, cap)
        for i, t in enumerate(trial.starts(seq)):
            path = trial.WORK / f"{name}-{i}.json"
            require(digest(path) == hashes[path.name], "Prediction changed")
            archived = json.loads(path.read_text())["rows"]["capacity_alert"]
            earlier = archived["decisions"]
            old = [earlier[str(p)]["alert"] for p in scalar.PRICES]
            counts["old_reversals"] += old != sorted(old)
            params = {
                "values": seq[t - 840 : t],
                "horizon": 6,
                "period": 24,
                "capacity": cap,
                "forecast_mode": "capacity_alert",
                "alert_selector": "brier",
                "alert_costs": trial.COSTS[0],
                "alert_scenarios": trial.COSTS[1:],
            }
            result = forecast(params)
            validate("forecast", result, Inputs(**params))
            require(result["forecast"] == archived["point"], "Changed point")
            d = result["alert_selection"]
            expected = reference(history[i : i + 113], cap)
            for k, score in expected.items():
                deviation = max(deviation, abs(score - d["brier_scores"][k]))
                counts["score_checks"] += 1
            require(deviation <= 1e-14, "Score")
            chosen = d["selected"]
            require(expected[chosen] <= min(expected.values()) + 1e-14, "Choice")
            methods[chosen] += 1
            decisions = {v["costs"]["miss"]: v for v in [d, *d["scenarios"]]}
            flags = [decisions[p]["alert"] for p in scalar.PRICES]
            counts["reversals"] += flags != sorted(flags)
            counts["cases"] += 1
            actual = max(seq[t : t + 6]) > cap
            for p, alarm, original in zip(scalar.PRICES, flags, old, strict=True):
                require(
                    decisions[p]["selected"] == chosen
                    and alarm == earlier[str(p)]["flags"][chosen],
                    "Signal",
                )
                r = results[p]
                r[
                    ("tp" if alarm else "fn") if actual else ("fp" if alarm else "tn")
                ] += 1
                r["changed"] += alarm != original
                r["recovered"] += alarm == actual != original
                r["lost"] += original == actual != alarm
    for p, r in results.items():
        r["cost"] = r["fp"] + p * r["fn"]
        alerts = r["tp"] + r["fp"]
        r["precision"] = r["tp"] / alerts if alerts else None
        r["recall"] = r["tp"] / (r["tp"] + r["fn"])
    return {
        "counts": counts,
        "choices": methods,
        "prices": results,
        "max_score_error": deviation,
    }


def report():
    network()
    verify()
    path = HERE / "results/energy-transfer.json"
    d = json.loads(path.read_text())
    plan = json.loads(trial.PLAN.read_text())
    proof = trial.WORK / "seal"
    meta = json.loads(proof.read_text())
    require(
        plan == d["receipt"]
        and plan["lock"] == LOCK
        and digest(Path(trial.__file__)) == plan["helpers"]["energy_transfer.py"]
        and digest(Path(scalar.__file__))
        == json.loads((HERE / "results/energy-audit.json").read_text())["adapter"]
        and digest(proof) == d["sealed"]
        and meta["plan"] == digest(trial.PLAN),
        "Sealed reference",
    )
    grid = trial.load()
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "source": digest(path),
        "scope": "Retrospective forecast component, known sources. Same 840 hours, 112 earlier horizons. Select by historical mean Brier score regardless of price. Check all scores against scalar recomputation, point forecasts and selected votes against sealed predictions. No promotion or latency claim.",
        "origins": {k: evaluate(k, grid, meta["hashes"]) for k in trial.SOURCES},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
