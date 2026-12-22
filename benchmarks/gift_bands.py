"""Cross-check Q05 interval coverage on the original and missing-history strata."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import gift_grouped
import gift_single
import gift_weather
from check import HERE, LOCK, digest, require
from gift_single import DATA, INDEX, PARTS

RESULTS = HERE / "results"
LOADERS = {"single": gift_single, "grouped": gift_grouped, "weather": gift_weather}


def predictions(trial, report):
    paths = [
        p
        for p in DATA.glob(f"{trial}-*/predictions.json")
        if digest(p) == report["sealed"]
    ]
    require(len(paths) == 1, "Missing or ambiguous source")
    path = paths[0]
    pin = report["receipt"]
    require(
        pin == json.loads((path.parent / "freeze.json").read_text())
        and pin["protocol"] == LOCK
        and pin["parts"] == digest(PARTS)
        and pin["adapter"] == digest(HERE / f"gift_{trial}.py"),
        "Scope",
    )
    manifest = json.loads(path.read_text())
    if trial == "single":
        yield from manifest
        return
    for i in range(len(manifest)):
        shard = path.parent / f"shard-{i}.jsonl"
        require(digest(shard) == manifest[shard.name], "Prediction shard")
        with shard.open() as stream:
            yield from map(json.loads, stream)


def classify(y, bounds):
    low, high = bounds
    require(math.isfinite(high - low) and low <= high, "Invalid band")
    return "below" if y < low else "above" if y > high else "covered"


def measure(trial, report, truth, pending):
    counts = defaultdict(Counter)
    tables = defaultdict(dict)
    paired = defaultdict(Counter)
    gaps = trial == "gaps"
    for key, index, row in predictions(trial, report):
        item = key, index
        if gaps:
            y = pending.pop(item)
        else:
            y = truth.pop(item)
        c = counts[key]
        c["origins"] += 1
        if row.get("error"):
            c["excluded"] += 1
            if not gaps:
                require(item not in pending, "Repeated missing history")
                pending[item] = y
            continue
        if any(v is None or not math.isfinite(v) for v in y):
            c["missing_target"] += 1
            continue
        c["scored"] += 1
        c["zero_scale"] += row["scale"] == 0
        bands = {"rolling": row["bands"]} if gaps else row["bands"]
        require("rolling" in bands, "Missing baseline")
        for method, limits in bands.items():
            leads = tables[key].setdefault(method, [Counter() for _ in y])
            for lead, actual, pair in zip(leads, y, limits, strict=True):
                lead[classify(actual, pair)] += 1
                lead["width_sum"] += pair[1] - pair[0]
        if "local" in bands:
            for v, a, b in zip(y, bands["rolling"], bands["local"], strict=True):
                x = classify(v, a) == "covered"
                z = classify(v, b) == "covered"
                paired[key][
                    "both"
                    if x and z
                    else "rolling_only"
                    if x
                    else "local_only"
                    if z
                    else "neither"
                ] += 1
    require(not truth and counts.keys() == report["groups"].keys(), "Universe")
    results = {}
    for key, c in counts.items():
        spec = report["groups"][key]
        require(
            c["origins"] == spec["origins"]
            and c["missing_target"] == spec["missing_target"]
            and c["zero_scale"] == spec["zero_scale"]
            and c["excluded"] == spec["refused" if gaps else "missing_history"],
            "Denominators",
        )
        for method, leads in tables[key].items():
            for i, lead in enumerate(leads, 1):
                n = lead["covered"] + lead["below"] + lead["above"]
                require(n > 0, "Empty lead")
                lead.update(width=lead.pop("width_sum") / n, lead=i, n=n)
            expected = spec["coverage"] if gaps else spec["methods"][method]["coverage"]
            coverage = sum(r["covered"] for r in leads) / sum(r["n"] for r in leads)
            require(math.isclose(coverage, expected, abs_tol=1e-12), "Coverage changed")
        results[key] = {
            "origins": c["origins"],
            "excluded": c["excluded"],
            "missing_target": c["missing_target"],
            "scored": c["scored"],
            "zero_scale": c["zero_scale"],
            "paired": dict(paired[key]),
            "methods": tables[key],
        }
    return results


def report():
    parts = json.loads(PARTS.read_text())
    require(
        parts["inventory"] == digest(INDEX)
        and parts["reader"] == digest(HERE / "gift_partitions.py"),
        "Reader",
    )
    evidence, pending, groups = {}, {}, {}
    for trial in [*LOADERS, "gaps"]:
        path = RESULTS / f"q05-{trial}.json"
        data = json.loads(path.read_text())
        evidence[path.name] = digest(path)
        truth = LOADERS[trial].load("targets") if trial in LOADERS else {}
        groups[trial] = measure(trial, data, truth, pending)
    require(not pending, "Unreconciled missing origins")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "sources": evidence,
        "parts": digest(PARTS),
        "groups": groups,
        "scope": "Diagnostic after sealing. Only the 18 configurations without known M4 or electricity overlap. Join missing-history predictions to the exact original omissions. Discard incomplete targets. Include zero scales for coverage. Mean width in native units by lead. No nominal confidence level, refit or new forecasts.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
