"""Audit the component study by running the original engine on every context."""

import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean, median

import calendar_switch as s
from check import HERE, digest, require

from model_pool_mcp.statistics import forecast

RESULT = HERE / "results/calendar-switch.json"


def audit_one(job):
    name, p, context, actual, record = job
    used, one, two, _, _, calendar, switched = record

    def loss(points):
        if name in s.PERIODS:
            return fmean(
                200 * abs(x - y) / (abs(x) + abs(y)) if x or y else 0
                for x, y in zip(actual, points, strict=True)
            )
        return fmean(abs(x - y) for x, y in zip(actual, points, strict=True))

    def predict(mode):
        return forecast(
            {"values": context, "horizon": p // 2, "period": p, "forecast_mode": mode}
        )

    alone = predict("seasonal_single")
    pair = predict("seasonal_pair")
    long = [median(context[j::p]) for j in range(p // 2)]
    require(
        loss(alone["forecast"]) == one
        and loss(pair["forecast"]) == two
        and loss(long) == calendar
        and (calendar if used else two) == switched
        and pair["selection"]["best_single"] == alone["selection"]["selected"][0],
        "Reproduction",
    )
    members = pair["selection"]["selected"]
    if len(members) == 1:
        require(one == two and pair["forecast"] == alone["forecast"], "Unchanged")
    # Review the fixed rules as additional controls on these same windows.
    fixed = {
        k: loss(path)
        for k, path in s.replay.duo_score.proposals(context, p, len(context)).items()
        if "+" not in k
    }
    return name, len(members) == 2, one - two, fixed


def jobs(receipt):
    require(
        receipt == s.replay.read(s.WORK / "seal") and receipt["plan"] == digest(s.PLAN),
        "Study",
    )
    latest = None
    for name, key, p, seq, issues in s.populations():
        if name != latest:
            require(digest(s.WORK / name) == receipt["hashes"][name], "Rows")
            rows = s.replay.read(s.WORK / name)
            latest = name
        for t, record in zip(issues, rows.get(key, []), strict=True):
            yield name, p, seq[t - 18 * p : t], seq[t : t + p // 2], record


def audit():
    data = s.replay.read(RESULT)
    results = defaultdict(Counter)
    fixed = defaultdict(lambda: defaultdict(list))
    with ProcessPoolExecutor(4) as pool:
        for name, paired, gain, controls in pool.map(
            audit_one, jobs(data["receipt"]), chunksize=100
        ):
            row = results[name]
            row["issues"] += 1
            if paired:
                row["paired"] += 1
                row["better" if gain > 0 else "worse" if gain < 0 else "tied"] += 1
            for k, value in controls.items():
                fixed[name][k].append(value)
    require(
        set(results) == set(data["cohorts"])
        and all(
            r["issues"] == data["cohorts"][k]["issues"] for k, r in results.items()
        ),
        "Coverage",
    )
    return {
        "script": digest(Path(__file__)),
        "engine": s.climate_trial.base.fingerprint(),
        "study": digest(RESULT),
        "choices": results,
        "fixed": {
            name: {k: fmean(values) for k, values in group.items()}
            for name, group in fixed.items()
        },
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, allow_nan=False, indent=2))
