"""Cross-check issued forecasts and their costs directly against regional year rows."""

import json
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import fmean, median

import climate_trial as trial
from check import HERE, digest, require

PAIR = "seasonal_pair"
SINGLE = "seasonal_single"
REPORT = HERE / "results/climate.json"


def audit():
    data = json.loads(REPORT.read_text())
    pin = json.loads(trial.PLAN.read_text())
    seal = json.loads((trial.WORK / "seal.json").read_text())
    require(data["receipt"] == seal and seal["plan"] == digest(trial.PLAN), "Source")
    totals = {}
    for variable, spec in pin["sources"].items():
        path = trial.ROOT / variable
        require(digest(path) == spec["sha256"], "Source")
        years = {}
        for line in path.read_text().splitlines():
            fields = line.split()
            code = fields[0]
            if 101 <= int(code[:3]) <= 109 and 2000 <= int(code[-4:]) <= 2025:
                key = code[:3], int(code[-4:])
                require(
                    len(fields) == 13
                    and key not in years
                    and code[3:6] == "0" + spec["element"],
                    "Format",
                )
                years[key] = list(map(float, fields[1:]))
        require(len(years) == 234, "Years")
        expected = data["aggregate"][variable]
        loss = {k: [] for k in (*trial.base.MODES, "calendar_median")}
        joint = Counter()
        bands = Counter()
        steps = Counter()
        for region in map(str, range(101, 110)):
            name = variable + "-" + region
            raw = trial.WORK / (name + ".json")
            require(digest(raw) == seal["hashes"][name], "Raw")
            rows = json.loads(raw.read_text())
            require(len(rows) == 16, "Coverage")
            for j, row in enumerate(rows):
                y = 2018 + j // 2
                t = 6 * (j % 2)
                actual = years[region, y][t : t + 6]
                historical = [
                    median(years[region, yr][month] for yr in range(y - 18, y))
                    for month in range(t, t + 6)
                ]
                arms = row["results"]
                require(
                    set(arms) == set(trial.base.MODES) and row["t"] == 216 + 6 * j,
                    "Issue",
                )
                errors = {}
                for mode, losses in loss.items():
                    point = (
                        historical if mode == "calendar_median" else arms[mode]["point"]
                    )
                    delta = [abs(a - b) for a, b in zip(actual, point, strict=True)]
                    losses.extend(delta)
                    errors[mode] = fmean(delta)
                    require(
                        isclose(
                            errors[mode],
                            data["results"][name]["semesters"][j][mode],
                            abs_tol=1e-10,
                        ),
                        "MAE",
                    )
                    if mode in arms:
                        bands[mode] += sum(
                            a <= obs <= b
                            for obs, (a, b) in zip(
                                actual, arms[mode]["band"], strict=True
                            )
                        )
                        steps["main"] += 1
                        steps["parity"] += sum(arms[mode]["parity"])
                selected = arms[PAIR]["selection"]["selected"]
                if len(selected) == 2:
                    joint["paired"] += 1
                    gain = errors[SINGLE] - errors[PAIR]
                    joint[
                        "improved" if gain > 0 else "worse" if gain < 0 else "tied"
                    ] += 1
                else:
                    require(arms[PAIR]["point"] == arms[SINGLE]["point"], "Single path")
                    joint["unchanged_single"] += 1
        require(joint["paired"] == expected["paired"], "Choices")
        for mode, values in loss.items():
            summary = expected["methods"][mode]
            require(
                len(values) == 864
                and isclose(fmean(values), summary["mae"], abs_tol=1e-10),
                "Scores",
            )
            if mode in bands:
                require(bands[mode] == summary["covered"], "Covered")
        totals[variable] = {"decisions": joint, "calls": steps, "covered": bands}
    return {
        "script": digest(Path(__file__)),
        "results": digest(REPORT),
        "totals": totals,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True, allow_nan=False))
