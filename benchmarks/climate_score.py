"""Evaluate the frozen seasonal choices, keeping inches and degrees separate."""

import json
import time
from statistics import fmean, median

import climate_trial as trial
import duo_score as base
from check import digest, require
from paired import paired

PAIR, SINGLE = base.PAIR, base.SINGLE
CONTROLS = (SINGLE, "rolling", "initial_single", "calendar_median")


def errors(seq, t):
    y = seq[t : t + 6]
    proposals = base.proposals(seq, 12, t)
    if t >= 216:
        proposals["calendar_median"] = [
            median(seq[j - 216 : t : 12]) for j in range(t, t + 6)
        ]
    return {
        key: fmean(abs(a - b) for a, b in zip(y, path, strict=True))
        for key, path in proposals.items()
    }


def fixed(seq):
    history = [errors(seq, t) for t in range(144, 216, 6)]
    names = base.proposals(seq, 12, 216)
    return {
        label: min(
            (k for k in names if ("+" in k) == pair),
            key=lambda k: fmean(r[k] for r in history),
        )
        for label, pair in (("initial_single", False), ("initial_pair", True))
    }


def evaluate(seq, rows):
    records = base.replay(seq, 12, rows)
    summary = base.evaluate(seq, 12, rows)
    frozen = fixed(seq)
    require(frozen["initial_single"] == records[0]["single"], "Development choice")
    for t, r in zip(range(216, 312, 6), records, strict=True):
        loss = errors(seq, t)
        require(
            loss[r["selection"]] == r["mae"][PAIR]
            and loss[r["single"]] == r["mae"][SINGLE],
            "Values",
        )
        r["mae"].update(
            {k: loss[v] for k, v in frozen.items()},
            calendar_median=loss["calendar_median"],
        )
    summary["initial"] = frozen
    for name in (*frozen, "calendar_median"):
        summary["methods"][name] = {
            "mae": fmean(r["mae"][name] for r in records),
            "saved_by_pair": paired(
                [(r["year"], r["mae"][PAIR], r["mae"][name]) for r in records]
            ),
        }
    summary["semesters"] = [r["mae"] for r in records]
    return summary


def aggregate(group):
    require(
        len(group) == 9 and all(len(r["semesters"]) == 16 for r in group.values()),
        "Population",
    )
    methods = {}
    for mode in next(iter(group.values()))["methods"]:
        result = {"mae": fmean(r["methods"][mode]["mae"] for r in group.values())}
        if mode in trial.base.MODES:
            result.update(
                covered=sum(
                    r["methods"][mode]["band"]["covered"] for r in group.values()
                ),
                points=sum(r["methods"][mode]["band"]["n"] for r in group.values()),
                seconds=sum(
                    r["methods"][mode]["resources"]["total_ms"] for r in group.values()
                )
                / 1000,
            )
        if mode != PAIR:
            result["regions"] = paired(
                [
                    (name, r["methods"][PAIR]["mae"], r["methods"][mode]["mae"])
                    for name, r in group.items()
                ]
            )
            result["years"] = paired(
                [
                    (j // 2, row[PAIR], row[mode])
                    for r in group.values()
                    for j, row in enumerate(r["semesters"])
                ]
            )
        methods[mode] = result
    gates = {
        mode: all(methods[mode][key]["interval"][0] > 0 for key in ("years", "regions"))
        for mode in CONTROLS
    }
    paired_count = sum(
        n for r in group.values() for k, n in r["pairs"].items() if "+" in k
    )
    return {"gates": gates, "paired": paired_count, "methods": methods}


def score():
    start = time.monotonic()
    grid, pin = trial.pin()
    receipt = json.loads((trial.WORK / "seal.json").read_text())
    paths = {name: trial.WORK / (name + ".json") for name in grid}
    require(
        pin == json.loads(trial.PLAN.read_text())
        and receipt["plan"] == digest(trial.PLAN)
        and receipt["hashes"] == {k: digest(f) for k, f in paths.items()}
        and 0 <= receipt["setup"] < 300,
        "Seal",
    )
    log = (trial.ROOT / "server.log").read_text()
    require(
        "duo_private_711" not in log and str(trial.ROOT) not in log, "Private markers"
    )
    results = {
        name: evaluate(seq, json.loads(paths[name].read_text()))
        for name, (_, seq) in grid.items()
    }
    data = {"receipt": receipt, "results": results}
    data["aggregate"] = {
        name: aggregate({k: r for k, r in results.items() if k.startswith(name + "-")})
        for name in trial.SOURCES
    }
    require(
        max(r["slowest_case"] for r in results.values())
        + data["receipt"]["setup"]
        + time.monotonic()
        - start
        < 300,
        "Budget",
    )
    data["promotion"] = False
    return data


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
