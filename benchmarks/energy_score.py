"""Audit one sealed energy run. Never send outcomes to the planning engine."""

import json
import math
import os
import tempfile
import time
from collections import Counter
from unittest.mock import patch

import energy_transfer as trial
from check import digest, require
from paired import interval

from model_pool_mcp.qualification import seal

CURRENT, PRIOR = trial.MODES


def issued(rows, price):
    alerts = {"always": True, "never": False}
    if price == trial.PRICES[0]:
        alerts[PRIOR] = rows[PRIOR].get("alert")
    if "error" in rows[CURRENT]:
        alerts[CURRENT] = None
        for rule in trial.RULES:
            alerts[rule] = alerts["without_" + rule] = None
    else:
        d = rows[CURRENT]["decisions"][str(price)]
        alerts.update(d["flags"])
        alerts[CURRENT] = d["alert"]
        for omit in trial.RULES:
            remaining = (k for k in trial.RULES if k != omit)
            best = min(remaining, key=d["loss"].__getitem__)
            alerts["without_" + omit] = d["flags"][best]
    return alerts


def compare(rows, price):
    stats = {}
    pairs = {}
    choices = Counter()
    for truth, case in rows:
        alerts = issued(case, price)
        signal = alerts[CURRENT]
        if signal is not None:
            choices[case[CURRENT]["decisions"][str(price)]["selected"]] += 1
        for name, value in alerts.items():
            r = stats.setdefault(name, Counter(tp=0, tn=0, fp=0, fn=0, failed=0))
            if value is None:
                r["failed"] += 1
                continue
            key = ("tp" if value else "fn") if truth else ("fp" if value else "tn")
            r[key] += 1
            if name == CURRENT or signal is None:
                continue
            pair = pairs.setdefault(
                name, Counter(recovered=0, lost=0, both_wrong=0, both_right=0)
            )
            if value == signal:
                pair["both_right" if truth == value else "both_wrong"] += 1
            else:
                pair["lost" if truth == value else "recovered"] += 1
    for r in stats.values():
        r["cost"] = r["fp"] + price * r["fn"] if not r["failed"] else None
        r["alert_precision"] = (
            r["tp"] / (r["tp"] + r["fp"]) if r["tp"] + r["fp"] else None
        )
        r["recall"] = r["tp"] / (r["tp"] + r["fn"]) if r["tp"] + r["fn"] else None
        r["accuracy"] = (r["tp"] + r["tn"]) / len(rows)
    return {"methods": stats, "against": pairs, "choices": choices}


def timing(rows):
    times = [r["seconds"] for r in rows]
    ordered = sorted(times)
    checks = [v for r in rows for v in r.get("parity", [])]
    return {
        "seconds": sum(times),
        "first": times[0],
        "warm_seconds": sum(times[1:]),
        "p50": ordered[math.ceil(0.5 * len(times)) - 1],
        "p95": ordered[math.ceil(0.95 * len(times)) - 1],
        "max_seconds": max(times),
        "peak_kib": max(r["peak"] for r in rows),
        "traced": sum("error" not in r for r in rows),
        "failures": dict(Counter(r["error"] for r in rows if "error" in r)),
        "refusals": len(checks) // 3,
        "parity_checked": len(checks),
        "parity_passed": sum(checks),
    }


def summarize(cases):
    switches = Counter()
    errors = {mode: [] for mode in trial.MODES}
    for future, rows in cases:
        for mode in trial.MODES:
            if "point" in rows[mode]:
                errors[mode].append(abs(max(rows[mode]["point"]) - future))
        if "decisions" in rows[CURRENT]:
            d = rows[CURRENT]["decisions"]
            for a, b in (("1", "5"), ("5", "20")):
                switches[a + "-" + b + "-method"] += (
                    d[a]["selected"] != d[b]["selected"]
                )
                switches[a + "-" + b + "-signal"] += d[a]["alert"] != d[b]["alert"]
                switches[a + "-" + b + "-reversal"] += (
                    d[a]["alert"] and not d[b]["alert"]
                )
    return {
        "timing": {k: timing([rows[k] for _, rows in cases]) for k in trial.MODES},
        "switches": switches,
        "peak_mae": {k: sum(v) / len(v) if v else None for k, v in errors.items()},
    }


def evaluate(names, grid, hashes):
    records = []
    measured = []
    evidence = {}
    longest = 0
    for name in names:
        seq = grid[name]
        cap = trial.threshold(seq)
        for j, t in enumerate(trial.starts(seq)):
            file = trial.WORK / f"{name}-{j}.json"
            evidence[file.name] = hashes[file.name]
            case = json.loads(file.read_text())
            longest = max(case["elapsed"], longest)
            rows = case["rows"]
            require(
                set(rows) == set(trial.MODES)
                and all(
                    len(r.get("parity", [])) == (3 if j % 112 == 0 else 0)
                    for r in rows.values()
                ),
                "Audit population",
            )
            peak = max(seq[t : t + trial.STEP])
            measured.append((peak, rows))
            records.append((peak > cap, rows))
    return {
        "cases": len(records),
        "excesses": sum(y for y, _ in records),
        "max_elapsed": longest,
        "evidence": seal(evidence),
        **summarize(measured),
        "comparisons": {str(w): compare(records, w) for w in trial.PRICES},
    }


def score():
    start = time.monotonic()
    grid, pin = trial.pin()
    path = trial.WORK / "seal"
    receipt = json.loads(path.read_text())
    hashes = receipt["hashes"]
    require(
        receipt["plan"] == digest(trial.PLAN)
        and pin == json.loads(trial.PLAN.read_text())
        and set(hashes)
        == {
            f"{name}-{j}.json"
            for name, seq in grid.items()
            for j in range(len(trial.starts(seq)))
        }
        and all(digest(trial.WORK / k) == sha for k, sha in hashes.items()),
        "Seal",
    )
    series = {k: evaluate([k], grid, hashes) for k in grid}
    sources = {
        k: evaluate(spec["series"], grid, hashes) for k, spec in trial.SOURCES.items()
    }
    gains = []
    for source, r in sources.items():
        stats = r["comparisons"][str(trial.PRICES[0])]["methods"]
        if all(stats[m]["cost"] is not None for m in trial.MODES):
            gains.append(
                (source, stats[PRIOR]["cost"] - stats[CURRENT]["cost"], r["cases"])
            )
    bound = interval(gains) if len(gains) == len(sources) else None
    longest = (
        receipt["setup"]
        + max(r["max_elapsed"] for r in series.values())
        + time.monotonic()
        - start
    )
    require(longest < trial.LIMIT, "Deadline")
    return {
        "receipt": pin,
        "sealed": digest(path),
        "max_case": longest,
        "cost_reduction_per_horizon_interval": bound,
        "series": series,
        "origins": sources,
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as d,
        patch.dict(os.environ, XDG_RUNTIME_DIR=d, MODEL_POOL_HOME=d),
    ):
        print(json.dumps(score(), indent=2, allow_nan=False))
