"""Audit event-level gains and the sensitivity to late true positives in Q02."""

import itertools
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path

from check import HERE, LOCK, digest, require
from nab_dev import DATA, load, score
from nab_online import FILES, METHODS, read_series

PLAN = HERE / "alarm-review-plan.json"
SOURCE = HERE / "results/q02-online.json"
COST = HERE / "results/q02-cost.json"


def replay(times, windows, alerts, cooldown):
    require(
        all(type(i) is int and 0 <= i < len(times) for i in alerts)
        and all(b - a > cooldown for a, b in itertools.pairwise(alerts)),
        "Bad alarm indices",
    )
    active = [
        (max(a, times[0]), min(b, times[-1]))
        for a, b in windows
        if b >= times[0] and a <= times[-1]
    ]
    first = [None] * len(active)
    fp = repeats = cursor = 0
    for i in alerts:
        t = times[i]
        while cursor < len(active) and active[cursor][1] < t:
            cursor += 1
        if cursor == len(active) or t < active[cursor][0]:
            fp += 1
        elif first[cursor] is None:
            first[cursor] = (t - active[cursor][0]).total_seconds()
        else:
            repeats += 1
    original = score(times, windows, alerts)
    require(
        original["fp"] == fp
        and original["repeats"] == repeats
        and original["events"] == len(first)
        and original["delay_s"] == [d for d in first if d is not None],
        "Event mismatch",
    )
    return first, original


def pair(team, single):
    counts = Counter()
    for a, b in zip(team, single, strict=True):
        if a is None:
            key = "both_missed" if b is None else "lost"
        elif b is None:
            key = "gained"
        else:
            key = "earlier" if a < b else "later" if a > b else "same"
        counts[key] += 1
    return {
        k: counts[k]
        for k in ("both_missed", "lost", "gained", "earlier", "later", "same")
    }


def delay_difference(team, single):
    added = lost = shared = 0
    for a, b in zip(team, single, strict=True):
        if a is not None and b is not None:
            shared += a - b
        elif a is not None:
            added += a
        elif b is not None:
            lost += b
    require(
        added - lost + shared
        == sum(t for t in team if t is not None)
        - sum(t for t in single if t is not None),
        "Unbalanced delay",
    )
    return {"gained_s": added, "lost_s": lost, "shared_delta_s": shared}


def cost_seconds(first, fp, missed, hour, capped):
    # Work in seconds of unit cost so exact ties survive conversion to hours.
    limit = 3600 * missed
    total = fp * 3600
    for delay in first:
        if delay is None:
            total += limit
        else:
            require(delay >= 0 and int(delay) == delay, "Expected whole seconds")
            charge = int(delay) * hour
            total += min(limit, charge) if capped else charge
    return total


def review(rows, plan, prior=None):
    methods = (*METHODS, *plan["controls"])
    first = {k: [d for row in rows for d in row[k][0]] for k in methods}
    false = {k: sum(row[k][1]["fp"] for row in rows) for k in methods}
    scenarios = []
    for missed, hour in itertools.product(plan["miss"], plan["hour"]):
        scenario = {"per_missed": missed, "per_hour": hour}
        for capped in (False, True):
            costs = {
                k: cost_seconds(first[k], false[k], missed, hour, capped)
                for k in methods
            }
            if prior and not capped:
                original = [
                    s
                    for s in prior["scenarios"]
                    if s["per_missed"] == missed and s["per_hour"] == hour
                ]
                require(
                    len(original) == 1
                    and all(
                        math.isclose(
                            original[0]["cost"][k], costs[k] / 3600, rel_tol=1e-12
                        )
                        for k in METHODS
                    ),
                    "Published costs differ",
                )
            scenario["capped" if capped else "original"] = {
                "best": sorted(k for k in costs if costs[k] == min(costs.values())),
                "cost": {k: v / 3600 for k, v in costs.items()},
            }
        scenarios.append(scenario)
    return {
        "series": len(rows),
        "events": len(first["online"]),
        "false": false,
        "missed": {k: seq.count(None) for k, seq in first.items()},
        "online_vs": {
            k: pair(first["online"], first[k]) for k in METHODS if k != "online"
        },
        "online_delay_vs": {
            k: delay_difference(first["online"], first[k])
            for k in METHODS if k != "online"
        },
        "scenarios": scenarios,
    }


def report():
    plan = json.loads(PLAN.read_text())
    require(
        digest(SOURCE) == plan["report"] and digest(COST) == plan["costs"],
        "Report drift",
    )
    source = json.loads(SOURCE.read_text())
    prior = json.loads(COST.read_text())
    receipt = source["receipt"]
    spec, _, _ = load()
    catalog = json.loads(FILES.read_text())
    require(
        receipt["lock"] == LOCK
        and digest(FILES) == receipt["inventory"]
        and receipt["reference"] == digest(HERE / "nab_dev.py")
        and receipt["evaluator"] == digest(HERE / "nab_online.py")
        and prior["source"] == digest(SOURCE)
        and prior["evaluator"] == digest(HERE / "alarm_cost.py"),
        "Receipt mismatch",
    )
    path = DATA / (receipt["alerts_sha256"] + ".json")
    require(digest(path) == receipt["alerts_sha256"], "Alerts changed")
    predictions = json.loads(path.read_text())
    require(
        set(predictions) == set(catalog) == set(source["series"])
        and len(catalog) == 24,
        "Missing series",
    )
    labels = json.loads((DATA / "windows.json").read_text())
    rows = {}
    for key, entry in catalog.items():
        times = read_series(key, entry)[0][spec["warmup"] :]
        saved = source["series"][key]
        windows = [
            (datetime.fromisoformat(a), datetime.fromisoformat(b))
            for a, b in labels[key]
        ]
        require(
            len(times) == saved["calls"] and set(predictions[key]) == set(METHODS),
            "Incomplete series",
        )
        alerts = predictions[key] | {
            "silent": [],
            "periodic": list(range(0, len(times), spec["cooldown"] + 1)),
        }
        rows[key] = {}
        for name, indices in alerts.items():
            first, original = replay(times, windows, indices, spec["cooldown"])
            original["false_per_day"] = original["fp"] / saved["days"]
            if name in METHODS:
                require(original == saved["results"][name], "Different scores")
            rows[key][name] = (first, original)
    output = {
        "plan": digest(PLAN),
        "adapter": digest(Path(__file__)),
        "alerts": digest(path),
        "promotion": False,
    }
    for split in ("dev", "evaluation"):
        selected = {k: v for k, v in rows.items() if catalog[k]["split"] == split}
        output[split] = review(list(selected.values()), plan, prior[split])
        if split == "evaluation":
            output["by_directory"] = {
                g: review(
                    [v for k, v in selected.items() if k.startswith(g + "/")], plan
                )
                for g in sorted({k.split("/")[0] for k in selected})
            }
    return output


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
