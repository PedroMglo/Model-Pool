"""Score signed predictions from both cities before releasing any labels."""

import json
import math
import os
import tempfile
import time
from collections import Counter, defaultdict
from unittest.mock import patch

import mobility as study
import numpy as np
from check import digest, require
from tsb_review import robust
from tsb_score import evaluate, load_metric

from model_pool_mcp.qualification import seal
from model_pool_mcp.statistics import forecast


def load(key):
    folder = study.ROOT / key
    pin = json.loads((folder / "seal").read_text())
    names = (
        {f"{i}.json" for i, _ in study.blocks(study.SOURCES[key]["days"])}
        if key != "closures"
        else {"0.json"}
    )
    require(
        pin["plan"] == digest(study.PLAN)
        and names == set(pin["files"])
        and all(digest(folder / f) == v for f, v in pin["files"].items()),
        "Prediction integrity",
    )
    return pin


def ratio(a, b):
    return a / b if b else None


def audit(rows):
    elapsed = sorted(r["seconds"] for r in rows)
    checks = [r["parity"] for r in rows]
    require(
        all(
            v == [True] * (3 if i in (0, len(rows) - 1) else 2)
            for i, v in enumerate(checks)
        ),
        "Parity",
    )
    return {
        "calls": len(rows),
        "checks": sum(map(len, checks)),
        "critical_refusals": min(2, len(rows)),
        "seconds": math.fsum(elapsed),
        "p50": elapsed[math.ceil(0.5 * len(rows)) - 1],
        "p95": elapsed[math.ceil(0.95 * len(rows)) - 1],
        "max_seconds": elapsed[-1],
        "peak_kib": max(r["peak"] for r in rows),
    }


def variants(y, t, h, records):
    cap = study.capacity(y)
    individual = {"last": [y[t - 1]] * h, "seasonal_naive": y[t - 7 : t - 7 + h]}
    for mode in study.MODES:
        actual = records[mode]
        inputs = study.prediction(y, t, h, mode)
        control = forecast(inputs, research=True)
        require(
            control["forecast"] == actual["point"]
            and control["method"] == actual["method"]
            and control["empirical_band"] == actual["band"]
            and actual["alert"] == (max(actual["point"]) > cap),
            "Core divergence",
        )
        yield mode, actual["point"], actual["band"]
        for name, points in control["candidates"].items():
            require(
                individual.setdefault(name, points) == points, "Different single rule"
            )
            reduced = forecast(inputs, omit=(name,))
            yield mode + ".without." + name, reduced["forecast"], None
    for name, point in individual.items():
        yield "single." + name, point, None


def decision(y, estimate, cap, band):
    require(
        len(y) == len(estimate) > 0 and all(math.isfinite(x) for x in estimate),
        "Forecast",
    )
    alert, event = max(estimate) > cap, max(y) > cap
    kind = ("t" if alert == event else "f") + ("p" if alert else "n")
    return {
        "kind": kind,
        "days": len(y),
        "absolute": math.fsum(abs(a - b) for a, b in zip(y, estimate, strict=True)),
        "peak_error": abs(max(estimate) - max(y)),
        "covered": sum(lo <= v <= hi for v, (lo, hi) in zip(y, band, strict=True))
        if band is not None
        else None,
    }


def aggregate(rows):
    n = len(rows)
    days = sum(r["days"] for r in rows)
    c = Counter(r["kind"] for r in rows)
    tp, fp, fn, tn = (c[k] for k in ("tp", "fp", "fn", "tn"))
    return {
        "origins": n,
        "days": days,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "loss": fp + 5 * fn,
        "precision": ratio(tp, tp + fp),
        "coverage": (tp + fp) / n,
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "mae": math.fsum(r["absolute"] for r in rows) / days,
        "peak_mae": math.fsum(r["peak_error"] for r in rows) / n,
        "band_coverage": sum(r["covered"] for r in rows) / days
        if all(r["covered"] is not None for r in rows)
        else None,
    }


def marginal(before, after):
    a = {i for i, r in enumerate(before) if r["kind"].startswith("f")}
    b = {i for i, r in enumerate(after) if r["kind"].startswith("f")}
    return {
        "corrected": len(a - b),
        "introduced": len(b - a),
        "both_wrong": len(a & b),
        "lower_mae": sum(
            y["absolute"] < x["absolute"] for x, y in zip(before, after, strict=True)
        ),
        "higher_mae": sum(
            y["absolute"] > x["absolute"] for x, y in zip(before, after, strict=True)
        ),
    }


def city(key):
    y = study.daily(key)
    cap = study.capacity(y)
    costs = defaultdict(list)
    records = defaultdict(list)
    longest = 0
    for t, h in study.blocks(len(y)):
        group = json.loads((study.ROOT / key / f"{t}.json").read_text())
        longest = max(longest, group["elapsed"])
        require(set(group["results"]) == set(study.MODES), "Forecast modes")
        for arm, r in group["results"].items():
            costs[arm].append(r)
        for arm, point, band in variants(y, t, h, group["results"]):
            records[arm].append(decision(y[t : t + h], point, cap, band))
    n = len(study.blocks(len(y)))
    require(all(len(r) == n for r in records.values()), "Incomplete rule")
    return {
        "capacity": cap,
        "longest": longest,
        "methods": {k: aggregate(v) for k, v in records.items()},
        "usage": {k: audit(v) for k, v in costs.items()},
        "selected": {
            k: dict(Counter(r["method"] for r in v)) for k, v in costs.items()
        },
        "versus": {
            m: {
                k: marginal(v, records[m])
                for k, v in records.items()
                if k != m
                and (k in study.MODES or k.startswith(("single.", m + ".without.")))
            }
            for m in study.MODES
        },
    }


def closures():
    group = json.loads((study.ROOT / "closures/0.json").read_text())
    records = group["results"]
    require(set(records) == set(study.ANOMALIES), "Closure arms")
    values = study.series("seoul")
    status = [r["Functioning Day"] for r in study.source("seoul")]
    require(set(status) == {"Yes", "No"}, "Service labels")
    y = np.asarray([s == "No" for s in status], dtype=int)
    scores = {k: np.asarray(r["scores"]) for k, r in records.items()}
    scores["agreement"] = np.minimum(
        scores["retrospective"] / 0.1, scores["temporal"] / 6
    )
    scores["robust"] = np.concatenate(
        [robust(np.asarray(w, dtype=float)) for w in study.windows(values)]
    )
    scores["zero"] = np.asarray([int(v == 0) for v in values])
    methods = {}
    metric = load_metric()
    for arm, v in scores.items():
        flags = v > (3 if arm == "robust" else 0)
        tp = int(y[flags].sum())
        fp = int(flags.sum()) - tp
        fn = int(y.sum()) - tp
        methods[arm] = {
            **evaluate(y, v, flags.astype(int), metric),
            "tp": tp,
            "fn": fn,
            "fp": fp,
            "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
        }
    return {
        "longest": group["elapsed"],
        "hours": len(y),
        "positive": int(y.sum()),
        "methods": methods,
        "usage": {k: audit([r]) for k, r in records.items()},
    }


def report():
    start = time.monotonic()
    pin = study.pin()
    require(pin == json.loads(study.PLAN.read_text()), "Drift")
    receipts = {k: load(k) for k in study.KEYS}
    results = {k: city(k) if k != "closures" else closures() for k in study.KEYS}
    scoring = time.monotonic() - start
    for key, result in results.items():
        result["evidence"] = seal(receipts[key])
        result["max_case"] = result["longest"] + receipts[key]["overhead"] + scoring
        require(result["max_case"] < study.LIMIT, "Deadline")
    return {"receipt": pin, "results": results}


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as h,
        patch.dict(os.environ, MODEL_POOL_HOME=h, XDG_RUNTIME_DIR=h),
    ):
        print(json.dumps(report(), indent=2, allow_nan=False))
