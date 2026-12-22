"""Replication on reserved historical windows. This is a component, not an MCP replay."""

import json
import sys
import time
from collections import Counter
from statistics import fmean

import calendar_replay as replay
import climate_trial
import m4_inventory as m4
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save

PLAN = HERE / "calendar-switch-plan.json"
WORK = climate_trial.ROOT / "switch"
PERIODS = ("quarterly", "monthly")
ERAS = (1922, 1948, 1974)
METHODS = ("single", "pair", "expanded_single", "expanded_pair", "calendar", "switch")
LONG = replay.LONG


def pin():
    verify()
    files = replay.read(m4.INDEX)
    require(
        files["lock"] == LOCK and files["adapter"] == digest(HERE / "m4_inventory.py"),
        "Index",
    )
    for key in PERIODS:
        info = files["archives"][key]
        require(
            not info["possible_overlap_m3"]
            and digest(m4.DATA / (key + ".zip")) == info["sha256"],
            "M4",
        )
    for name, item in climate_trial.SOURCES.items():
        require(digest(climate_trial.ROOT / name) == item["sha256"], "NOAA")
    return {
        "protocol": LOCK,
        "network": network(),
        "m4": digest(m4.INDEX),
        "climate": digest(climate_trial.PLAN),
        "prior": digest(HERE / "results/calendar.json"),
        "python": sys.version,
        "helpers": {
            p: digest(HERE / p)
            for p in (
                "calendar_switch.py",
                "calendar_replay.py",
                "climate_trial.py",
                "duo_score.py",
                "m4_inventory.py",
                "check.py",
                "horizon_trial.py",
            )
        },
        "methods": list(METHODS),
        "design": "Historical component experiment. M4 monthly and quarterly training histories only. Use every eligible series once with the final training semester held out and 18 years of context. No official target numbers, no Q04 rescoring. In nClimDiv use 1922-47, 1948-73 and 1974-99, each a disjoint 26-year block with 16 evaluation semesters in its last 8 years. Nine regions per variable. Entirely disjoint dates from development, same regions. Report each cohort separately.",
        "choice": "Use calendar alone only if its mean absolute error is strictly lower and it wins at least 7 of the past 12 semesters against BOTH the current original single and original selection permitting pairs. Otherwise keep original selection. No explicit knowledge of data source in policy. Issue points before reading held-out values. Daily engine unchanged.",
        "test": "MAE for climate, sMAPE in percentage points on M4, 0/0 contributes zero. Equal weight per horizon. Report gains against both original choices and expanded choices, regression counts and uses. Require strictly better than single and pair for every cohort. No promotion or tuning.",
        "limit": "Single process. 60 seconds per series, zero model calls. Diagnostic only.",
    }


def select(prefix, p):
    require(len(prefix) == 18 * p and p in (12, 4), "Window")
    history = []
    h = p // 2
    for t in range(12 * p, len(prefix), h):
        history.append(
            {
                k: fmean(abs(a - b) for a, b in zip(prefix[t : t + h], v, strict=True))
                for k, v in replay.paths(prefix[:t], p).items()
            }
        )
    single, pair = replay.choose(history, replay.BASE)
    expanded = replay.choose(history, replay.NAMES)
    use = all(
        fmean(row[LONG] for row in history) < fmean(row[k] for row in history)
        and sum(row[LONG] < row[k] for row in history) >= 7
        for k in (single, pair)
    )
    values = replay.paths(prefix, p)
    names = (single, pair, *expanded, LONG, LONG if use else pair)
    return {k: values[name] for k, name in zip(METHODS, names, strict=True)}, use


def populations():
    for freq in PERIODS:
        p = 4 if freq == "quarterly" else 12
        for key, seq, targets in m4.records(freq):
            require(targets is None, "No targets")
            yield (
                freq,
                key,
                p,
                seq,
                [len(seq) - p // 2] if len(seq) >= 18 * p + p // 2 else [],
            )
    for name in climate_trial.SOURCES:
        all_years = {}
        for line in (climate_trial.ROOT / name).read_text().splitlines():
            region, year = int(line[:3]), int(line[6:10])
            if region in climate_trial.REGIONS and 1922 <= year < 2000:
                require((region, year) not in all_years, "Date")
                monthly = [float(line[i : i + 7]) for i in range(10, 94, 7)]
                require(
                    all(
                        (-50 <= x <= 140 if name == "temperature" else 0 <= x <= 99.99)
                        for x in monthly
                    ),
                    "Value",
                )
                all_years[region, year] = monthly
        for era in ERAS:
            for region in climate_trial.REGIONS:
                seq = [x for y in range(era, era + 26) for x in all_years[region, y]]
                yield f"{name}-{era}", str(region), 12, seq, list(range(216, 312, 6))


def loss(actual, points, relative):
    errors = [
        (200 * abs(x - y) / (abs(x) + abs(y)) if x or y else 0)
        if relative
        else abs(x - y)
        for x, y in zip(actual, points, strict=True)
    ]
    return fmean(errors)


def run():
    start = time.monotonic()
    require(pin() == replay.read(PLAN), "Plan")
    WORK.mkdir()
    counts = {}
    outcomes = {}
    maximum = 0
    for name, key, p, seq, issues in populations():
        begin = time.monotonic()
        count = counts.setdefault(name, Counter())
        count["all"] += 1
        count["short"] += int(not issues)
        records = outcomes.setdefault(name, {})
        if issues:
            require(key not in records, "ID")
            rows = []
            for t in issues:
                choices, used = select(seq[t - 18 * p : t], p)
                actual = seq[t : t + p // 2]
                rows.append(
                    [
                        used,
                        *[loss(actual, choices[k], name in PERIODS) for k in METHODS],
                    ]
                )
            records[key] = rows
        maximum = max(maximum, time.monotonic() - begin)
        require(maximum < 60, "Time")
    require(pin() == replay.read(PLAN), "End")
    for name, rows in outcomes.items():
        save(WORK / name, rows)
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "hashes": {name: digest(WORK / name) for name in outcomes},
            "counts": counts,
            "seconds": time.monotonic() - start,
            "max_series": maximum,
        },
    )


def summarize(rows):
    totals = {k: [] for k in METHODS}
    uses = 0
    for group in rows.values():
        for used, *errors in group:
            uses += used
            for key, err in zip(METHODS, errors, strict=True):
                totals[key].append(err)
    means = {k: fmean(r) for k, r in totals.items()}
    new = totals["switch"]

    def delta(values):
        return {
            "better": sum(x < y for x, y in zip(new, values, strict=True)),
            "worse": sum(x > y for x, y in zip(new, values, strict=True)),
        }

    return {
        "series": len(rows),
        "issues": len(new),
        "calendar_uses": uses,
        "error": means,
        "change": {k: delta(r) for k, r in totals.items() if k != "switch"},
        "beats_both": means["switch"] < min(means["single"], means["pair"]),
    }


def score():
    receipt = replay.read(WORK / "seal")
    require(pin() == replay.read(PLAN) and receipt["plan"] == digest(PLAN), "Seal")
    require(
        set(receipt["hashes"])
        == {*PERIODS, *(f"{v}-{y}" for v in climate_trial.SOURCES for y in ERAS)},
        "Cohorts",
    )
    groups = {}
    for name, sha in receipt["hashes"].items():
        require(digest(WORK / name) == sha, "Drift")
        group = replay.read(WORK / name)
        result = summarize(group)
        count = receipt["counts"][name]
        n = replay.read(m4.INDEX)["archives"][name]["count"] if name in PERIODS else 9
        require(
            result["series"] + count["short"] == count["all"] == n
            and all(len(x) == (1 if name in PERIODS else 16) for x in group.values()),
            "Coverage",
        )
        groups[name] = result
    return {
        "receipt": receipt,
        "cohorts": groups,
        "all": all(r["beats_both"] for r in groups.values()),
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        run()
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
    else:
        raise SystemExit("pin | run | score")
