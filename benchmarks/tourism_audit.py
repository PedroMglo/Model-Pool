"""Audit held-out semester indexing and compare each actual pair to its constituents."""

import json
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import tourism_trial as trial
from check import HERE, digest, require

REPORT = HERE / "results/tourism.json"


def targets(path, freq, p):
    with ZipFile(path) as archive:
        raw = archive.read(f"tourism_{freq}_dataset.tsf").decode("latin-1").splitlines()
    require(f"@horizon {2 * p}" in raw, "Holdout")
    result = {}
    for line in raw[raw.index("@data") + 1 :]:
        key, _, seq = line.split(":")
        series = list(map(float, seq.split(",")))
        history, holdout = series[: -2 * p], series[-2 * p :]
        result[key] = (history, holdout[: p // 2])
    return result


def error(y, point):
    absolute = relative = 0
    for a, z in zip(y, point, strict=True):
        absolute += abs(z - a)
        if z != 0 or a != 0:
            relative += abs(z - a) / ((abs(z) + abs(a)) / 2)
    return absolute / len(y), relative * 100 / len(y)


def classify(a, b, team):
    if team < min(a, b):
        return "better_than_both"
    if team > max(a, b):
        return "worse_than_both"
    if team == min(a, b):
        return "tied_best"
    return "other"


def audit():
    data = json.loads(REPORT.read_text())
    plan = json.loads(trial.PLAN.read_text())
    proof = json.loads(trial.RECEIPT.read_text())
    require(proof == data["receipt"] and proof["plan"] == digest(trial.PLAN), "Receipt")
    totals = {}
    for freq, spec in plan["sources"].items():
        p = spec["period"]
        forecast = trial.ROOT / f"{freq}.json"
        dataset = trial.ROOT / f"{freq}.zip"
        require(
            digest(forecast) == proof["hashes"][freq]
            and digest(dataset) == spec["sha256"],
            "Files",
        )
        raw = targets(dataset, freq, p)
        rows = json.loads(forecast.read_text())
        require(
            len(raw) == spec["count"]
            and set(rows) == set(plan["inventory"][freq]["included"]),
            "Population",
        )
        scores = {mode: [] for mode in plan["modes"]}
        bands = Counter()
        cases = Counter()
        by_metric = {k: Counter() for k in ("mae", "smape")}
        for key, row in rows.items():
            history, y = raw[key]
            arms = row["results"]
            chosen = arms[trial.PAIR]["selection"]["selected"]
            expected = [
                median(history[i - j * p] for j in range(1, 19)) for i in range(p // 2)
            ]
            require(
                arms["history_median"]["point"] == expected
                and arms[trial.PAIR]["selection"]["best_single"]
                == arms[trial.SINGLE]["method"],
                "Direct control",
            )
            for mode, r in arms.items():
                scores[mode].append(error(y, r["point"]))
                bands[mode] += sum(
                    a <= v <= b for v, (a, b) in zip(y, r["band"], strict=True)
                )
            if len(chosen) == 1:
                require(
                    arms[trial.PAIR]["point"] == arms[trial.SINGLE]["point"],
                    "Single mismatch",
                )
                cases["unchanged_single"] += 1
                continue
            a, b = chosen
            require(
                arms[trial.PAIR]["point"]
                == [
                    (x + z) / 2
                    for x, z in zip(arms[a]["point"], arms[b]["point"], strict=True)
                ],
                "Components",
            )
            cases["paired"] += 1
            for i, counts in enumerate(by_metric.values()):
                team = scores[trial.PAIR][-1][i]
                counts[classify(scores[a][-1][i], scores[b][-1][i], team)] += 1
                counts["better_than_all_fixed"] += int(
                    team < min(scores[k][-1][i] for k in trial.FIXED)
                )
        for mode, values in scores.items():
            expected = data["results"][freq]["methods"][mode]
            require(
                expected["band"]["covered"] == bands[mode]
                and all(
                    isclose(
                        sum(x[i] for x in values) / len(values),
                        expected[k],
                        abs_tol=1e-10,
                    )
                    for i, k in enumerate(by_metric)
                ),
                "Score",
            )
        totals[freq] = {
            "calls": len(rows) * len(scores),
            "cases": cases,
            "active": by_metric,
        }
    return {
        "script": digest(Path(__file__)),
        "results": digest(REPORT),
        "totals": totals,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, allow_nan=False, indent=2))
