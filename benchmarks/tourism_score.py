"""Audit the sealed forecasts against training histories before scoring held-out points."""

import json
from collections import Counter
from math import ceil, fsum
from statistics import fmean, median

import duo_score as base
import tourism_trial as trial
from check import HERE, digest, require
from horizon_score import band_score
from paired import paired

PAIR, SINGLE = base.PAIR, base.SINGLE


def audit(x, p, arms, parity):
    h = p // 2
    require(len(x) == 18 * p and arms.keys() == set(trial.MODES), "Incomplete case")
    for r in arms.values():
        require(
            r["parity"] == [True] * (3 if parity else 2)
            and len(r["point"]) == len(r["band"]) == h
            and 0 < r["seconds"] <= 60
            and 0 < r["peak"] <= 1024**2,
            "Execution",
        )
    history = []
    previous = {k: [] for k in (PAIR, SINGLE)}
    for t in range(6 * p, len(x) + 1, h):
        paths = base.proposals(x, p, t)
        if len(history) >= 12:
            choices = {m: base.choose(history[-12:], pair=m == PAIR) for m in previous}
        if t == len(x):
            for m in previous:
                base.audit_arm(arms[m], paths, choices[m], previous[m][-12:], p)
            paths["history_median"] = [median(x[j::p]) for j in range(h)]
            for k in trial.FIXED:
                require(
                    arms[k]["point"] == paths[k]
                    and arms[k]["selection"]
                    == {
                        "fixed": True,
                        "selected": [k],
                        "origins": list(range(12 * p, 18 * p, h)),
                    },
                    "Fixed forecast",
                )
            return
        errors = {
            k: [abs(y - z) for y, z in zip(x[t : t + h], v, strict=True)]
            for k, v in paths.items()
        }
        if len(history) >= 12:
            for m, (name, _, _) in choices.items():
                previous[m].append((name, errors[name]))
        history.append({k: fmean(v) for k, v in errors.items()})


def losses(y, path):
    points = list(zip(y, path, strict=True))
    return {
        "smape": fmean(
            200 * abs(a - b) / (abs(a) + abs(b)) if a or b else 0 for a, b in points
        ),
        "mae": fmean(abs(a - b) for a, b in points),
    }


def summarize(rows, targets):
    methods = {}
    selected = {
        k: "+".join(row["results"][PAIR]["selection"]["selected"])
        for k, row in rows.items()
    }
    scores = {
        k: {
            m: dict(losses(targets[k], r["point"]), ms=r["seconds"] * 1000)
            for m, r in row["results"].items()
        }
        for k, row in rows.items()
    }
    for m in trial.MODES:
        series = {k: row["results"][m] for k, row in rows.items()}
        times = sorted(scores[k][m]["ms"] for k in rows)
        bands = [
            list(zip(targets[k], r["band"], strict=True)) for k, r in series.items()
        ]
        methods[m] = {
            "smape": fmean(v[m]["smape"] for v in scores.values()),
            "mae": fmean(v[m]["mae"] for v in scores.values()),
            "resources": {
                "p50_ms": median(times),
                "p95_ms": times[ceil(0.95 * len(times)) - 1],
                "total_ms": fsum(times),
                "max_rss_kib": max(r["peak"] for r in series.values()),
            },
            "band": band_score([q for b in bands for q in b]),
            "by_lead": [band_score(col) for col in zip(*bands, strict=True)],
            "simultaneous": sum(all(a <= y <= b for y, (a, b) in obs) for obs in bands),
        }
        if m != PAIR:
            methods[m]["saved_by_pair"] = {
                metric: paired(
                    [(k, v[PAIR][metric], v[m][metric]) for k, v in scores.items()]
                )
                for metric in ("smape", "mae", "ms")
            }
    active = paired(
        [
            (k, v[PAIR]["smape"], v[SINGLE]["smape"])
            for k, v in scores.items()
            if "+" in selected[k]
        ]
    )
    return {
        "cases": len(rows),
        "methods": methods,
        "selections": dict(Counter(selected.values())),
        "active_vs_single": active,
        "slowest_case": max(v["elapsed"] for v in rows.values()),
    }


def evaluate():
    pin = json.loads(trial.PLAN.read_text())
    receipt = json.loads(trial.RECEIPT.read_text())
    require(
        receipt["plan"] == digest(trial.PLAN)
        and pin["sources"] == trial.SOURCES
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Pin",
    )
    batches = {}
    for freq, spec in trial.SOURCES.items():
        path = trial.ROOT / f"{freq}.json"
        require(digest(path) == receipt["hashes"][freq], "Seal")
        rows = batches[freq] = json.loads(path.read_text())
        keys = pin["inventory"][freq]["included"]
        require(set(keys) == rows.keys() and len(keys) == len(rows), "Missing series")
        histories = {k: x for k, x, _ in trial.records(freq)}
        for j, k in enumerate(keys):
            require(0 < rows[k]["elapsed"] <= pin["case_seconds"], "Deadline")
            audit(histories[k], spec["period"], rows[k]["results"], j == 0)
    results = {}
    for freq, rows in batches.items():
        targets = {k: y for k, _, y in trial.records(freq, score=True) if k in rows}
        results[freq] = summarize(rows, targets)
    return {"receipt": receipt, "results": results, "promotion": False}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False))
