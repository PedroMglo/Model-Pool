"""Audit previously sealed M4 forecasts and resolve coverage by lead time."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require
from m4_inventory import DATA, INDEX, records


def predictions(frequency, report):
    paths = [
        p
        for p in DATA.glob(f"{frequency}-*/predictions.json")
        if digest(p) == report["sealed"]
    ]
    require(len(paths) == 1, "Missing or ambiguous run")
    path = paths[0]
    require(
        json.loads((path.parent / "freeze.json").read_text()) == report["receipt"],
        "Config",
    )
    manifest = json.loads(path.read_text())
    if frequency in ("weekly", "daily"):
        for key, row in manifest.items():
            require(row["id"] == key, "Misaligned series")
            yield row
    else:
        for i in range(len(manifest)):
            shard = path.parent / f"shard-{i}.jsonl"
            require(digest(shard) == manifest[shard.name], "Prediction shard")
            with shard.open() as stream:
                yield from map(json.loads, stream)


def errors(actual, predicted, scale):
    require(scale > 0 and len(actual) == len(predicted) > 0, "Invalid horizon")
    absolute = relative = 0.0
    for i, value in enumerate(actual):
        gap = abs(predicted[i] - value)
        absolute += gap
        relative += gap / (abs(value) + abs(predicted[i]))
    return 200 * relative / len(actual), absolute / (scale * len(actual))


def add_band(counts, scale, truth, band):
    for record, y, (lo, hi) in zip(counts, truth, band, strict=True):
        require(math.isfinite(hi - lo) and lo <= hi, "Invalid band")
        record["below" if y < lo else "above" if y > hi else "covered"] += 1
        record["width"] += (hi - lo) / scale


def assess(freq, spec):
    path = HERE / f"results/q04-{freq}.json"
    report = json.loads(path.read_text())
    require(
        report["receipt"]["inventory"] == digest(INDEX)
        and digest(DATA / f"{freq}.zip") == spec["sha256"]
        and not spec["possible_overlap_m3"],
        "Inventory",
    )
    n, h, lag = spec["count"], spec["horizon"], spec["mase_lag"]
    require(report["count"] == n and report["points"] == n * h, "Population")
    require(
        report["models_loaded"] == report["generative_calls"] == 0,
        "Unexpected inference",
    )
    target = {}
    for key, past, truth in records(freq, score=True):
        scale = math.fsum(
            abs(past[i] - past[i - lag]) for i in range(lag, len(past))
        ) / (len(past) - lag)
        target[key] = (scale, truth)
    require(len(target) == n, "Missing series")
    bands = defaultdict(lambda: [Counter() for _ in range(h)])
    totals = defaultdict(Counter)
    paired = Counter()
    control = "last" if lag == 1 else "naive2"
    engine = "adaptive" if freq == "weekly" else "rolling"
    for row in predictions(freq, report):
        scale, truth = target.pop(row["id"])
        forecasts = row.get("pred") or row.get("projections") or row["predictions"]
        measured = {k: errors(truth, v, scale) for k, v in forecasts.items()}
        s, m = measured[control]
        for k, (relative, absolute) in measured.items():
            totals[k].update(
                series=1,
                smape=relative,
                mase=absolute,
                baseline_smape=s,
                baseline_mase=m,
            )
        for k, band in (
            row["bands"] if "bands" in row else {"rolling": row["band"]}
        ).items():
            add_band(bands[k], scale, truth, band)
        base = measured[engine][1] < m
        local = measured["without_linear_trend"][1] < m
        paired[
            "both"
            if base and local
            else "only_rolling"
            if base
            else "only_removed"
            if local
            else "neither"
        ] += 1
    require(not target and totals.keys() == report["metrics"].keys(), "Scope")
    partial = {}
    for method, sums in totals.items():
        stats = report["metrics"][method]
        count = sums["series"]
        require(count == stats.get("cases", n), "Method coverage")
        if count < n:
            partial[method] = count
        owa = (
            sums["smape"] / sums["baseline_smape"]
            + sums["mase"] / sums["baseline_mase"]
        ) / 2
        require(
            math.isclose(owa, stats["owa"], rel_tol=1e-10)
            and math.isclose(sums["mase"] / count, stats["mase"], rel_tol=1e-10)
            and math.isclose(sums["smape"] / count, stats["smape"], rel_tol=1e-10),
            "Metric mismatch",
        )
    for mode, counts in bands.items():
        expected = report["covered"]
        if isinstance(expected, dict):
            expected = expected[mode]
        require(sum(c["covered"] for c in counts) == expected, "Band count")
        for lead, c in enumerate(counts, 1):
            require(c["below"] + c["above"] + c["covered"] == n, "Lead count")
            c.update(lead=lead, mean_scaled_width=c.pop("width") / n)
    return {
        "source": digest(path),
        "series": n,
        "points": n * h,
        "verified_metrics": len(totals),
        "partial_controls": partial,
        "over_naive2": dict(paired),
        "bands": dict(bands),
    }


def audit():
    data = json.loads(INDEX.read_text())
    require(data["lock"] == LOCK, "Protocol")
    groups = {k: assess(k, v) for k, v in data["archives"].items()}
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inventory": digest(INDEX),
        "series": sum(v["series"] for v in groups.values()),
        "points": sum(v["points"] for v in groups.values()),
        "groups": groups,
        "scope": "Post hoc recheck of all published metrics, same sealed forecasts and raw time series reader. No new forecasts or refit. Each method compared to Naive2 on its own eligible set. Strict lower absolute error per series counts as beating Naive2. Removed means component without global linear trend. Empirical widths in units of MASE scale. No nominal confidence guarantee.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
