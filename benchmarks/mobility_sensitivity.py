"""Post-hoc sensitivity to seasonality of the initial threshold. No new evidence."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import mobility
from check import HERE, LOCK, digest, require
from mobility_score import load, ratio

from model_pool_mcp.qualification import seal
from model_pool_mcp.statistics import forecast

BASE = HERE / "results/mobility.json"


def thresholds(y, t):
    require(t >= 84 and t <= len(y), "Missing history")
    past = sorted(y[t - 84 : t])
    return {
        "fixed": sorted(y[:84])[79],
        **{f"recent_{q}": past[(84 * q - 1) // 100] for q in (90, 95, 99)},
    }


def summarize(events, flags):
    require(len(events) == len(flags) > 0, "Population")
    c = Counter(zip(events, flags, strict=True))
    tp, fp, fn, tn = (
        c[k] for k in ((True, True), (False, True), (True, False), (False, False))
    )
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "loss": fp + 5 * fn,
        "precision": ratio(tp, tp + fp),
        "coverage": (tp + fp) / len(events),
        "specificity": ratio(tn, tn + fp),
        "recall": ratio(tp, tp + fn),
    }


def analyze(city, base):
    y = mobility.daily(city)
    groups = defaultdict(list)
    choices = Counter()
    for t, h in mobility.blocks(len(y)):
        recorded = json.loads((mobility.ROOT / city / f"{t}.json").read_text())[
            "results"
        ]
        for key, cap in thresholds(y, t).items():
            flags = {
                "always": True,
                "never": False,
                "last": y[t - 1] > cap,
                "previous_week": max(y[t - 7 : t - 7 + h]) > cap,
            }
            for mode in mobility.MODES:
                inputs = {**mobility.prediction(y, t, h, mode), "capacity": cap}
                prediction = forecast(inputs)
                if key == "fixed" or mode != "capacity_cost":
                    require(
                        prediction["forecast"] == recorded[mode]["point"],
                        "Unexpected change",
                    )
                elif prediction["method"] != recorded[mode]["method"]:
                    choices[key] += 1
                flags[mode] = max(prediction["forecast"]) > cap
            groups[key].append((max(y[t : t + h]) > cap, flags))
    profiles = {}
    for key, cases in groups.items():
        events, rows = zip(*cases, strict=True)
        methods = {k: summarize(events, [r[k] for r in rows]) for k in rows[0]}
        if key == "fixed":
            for arm in mobility.MODES:
                require(
                    all(
                        methods[arm][k] == base["methods"][arm][k]
                        for k in ("tp", "fp", "fn", "tn", "loss")
                    ),
                    "Fixed threshold replay",
                )
        profiles[key] = {
            "events": sum(events),
            "n": len(events),
            "selection_changes": choices[key],
            "methods": methods,
        }
    return profiles


def report():
    data = json.loads(BASE.read_text())
    pin = data["receipt"]
    require(
        pin == json.loads(mobility.PLAN.read_text())
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and all(
            seal(load(k)) == group["evidence"] for k, group in data["results"].items()
        ),
        "Receipt",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "base": digest(BASE),
        "scope": "Post-hoc offline replay. Original fixed demand threshold compared to the nearest-rank 90th, 95th and 99th percentiles over the most recent 84 days before each forecast. Recompute the cost selector with each change in capacity. Forecast windows and relative price five unchanged. Alert every week and never alert are descriptive controls. No independent replication or policy update.",
        "cities": {
            city: analyze(city, data["results"][city]) for city in mobility.SOURCES
        },
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
