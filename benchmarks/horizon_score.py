"""Independently replay every route and empirical interval on sealed MCP results."""

import json
import math
import time
from collections import Counter
from statistics import fmean

import horizon_trial as trial
from check import HERE, digest, require
from paired import paired

RESULT = HERE / "results/horizon.json"
POLICIES = {
    "simple": (),
    "without_rolling": ("phase",),
    "without_phase": ("rolling",),
    "prequential": ("rolling", "phase"),
}


def route(past, teams):
    require(len(past) == 12, "History")

    def error(name):
        return fmean(case[name] for case in past)

    best = min(("last", "seasonal_naive"), key=error)
    allowed = [best]
    for k in teams:
        if sum(case[k] < case[best] for case in past) >= 8:
            allowed.append(k)
    return min(allowed, key=error)


def band_score(pairs):
    n = len(pairs)
    covered = 0
    width = []
    scores = []
    for y, (a, b) in pairs:
        require(math.isfinite(a) and math.isfinite(b) and a <= b, "Band")
        covered += a <= y <= b
        width.append(b - a)
        scores.append(b - a + 20 * max(0, a - y, y - b))
    return {"n": n, "covered": covered, "width": fmean(width), "score": fmean(scores)}


def replay(seq, rows):
    require([row["t"] for row in rows] == list(trial.STARTS), "Origins")
    history = []
    records = []
    selected = []
    residuals = []
    elapsed = []
    for j, item in enumerate(rows):
        t = item["t"]
        arms = item["results"]
        expected = trial.MODES if t >= 144 else trial.MODES[:2]
        require(0 < item["elapsed"] <= 300 and set(arms) == set(expected), "Run")
        elapsed.append(item["elapsed"])
        for arm in arms.values():
            require(
                arm["parity"] == [True] * (3 if t in (144, 309) else 2)
                and len(arm["point"]) == len(arm["band"]) == 3
                and 0 < arm["peak"] <= 1024**2
                and 0 < arm["seconds"] <= 60,
                "Audit",
            )
        paths = {
            "last": [seq[t - 1]] * 3,
            "seasonal_naive": seq[t - 12 : t - 9],
            **{name: r["point"] for name, r in arms.items()},
        }
        if j >= 12:
            choices = {k: route(history[-12:], teams) for k, teams in POLICIES.items()}
            choice = choices["prequential"]
            if j >= 24:
                selected_arm = arms["prequential"]
                require(
                    selected_arm["method"] == choice
                    and paths["prequential"] == paths[choice]
                    and selected_arm["selection"]["prior_choices"] == selected[-12:],
                    "Policy replay",
                )
                for i, (lo, hi) in enumerate(selected_arm["band"]):
                    radius = sorted(v[i] for v in residuals[-12:])[-2]
                    x = paths[choice][i]
                    require(lo == x - radius and hi == x + radius, "Policy band")
                paths.update({k: paths[v] for k, v in choices.items()})
            selected.append(choice)
        actual = seq[t : t + 3]
        errors = {
            k: [abs(a - b) for a, b in zip(actual, v, strict=True)]
            for k, v in paths.items()
        }
        mae = {k: fmean(v) for k, v in errors.items()}
        history.append(mae)
        if j >= 12:
            residuals.append(errors[choice])
        if j >= 24:
            records.append(
                {
                    "actual": actual,
                    "arms": arms,
                    "choices": choices,
                    "mae": mae,
                    "year": 2000 + t // 12,
                }
            )
    return records, max(elapsed)


def evaluate(seq, rows):
    records, slowest = replay(seq, rows)
    summary = {}
    for k in records[0]["mae"]:
        summary[k] = {"mae": fmean(r["mae"][k] for r in records)}
        if k in POLICIES:
            summary[k]["choices"] = dict(Counter(r["choices"][k] for r in records))
        if k != "prequential":
            summary[k]["mae_saved_by_policy"] = paired(
                [(r["year"], r["mae"]["prequential"], r["mae"][k]) for r in records]
            )
        if k in trial.MODES:
            observations = [
                list(zip(r["actual"], r["arms"][k]["band"], strict=True))
                for r in records
            ]
            summary[k].update(
                band=band_score([pair for quarter in observations for pair in quarter]),
                simultaneous=sum(
                    all(lo <= y <= hi for y, (lo, hi) in pairs)
                    for pairs in observations
                ),
                by_lead=[band_score([q[i] for q in observations]) for i in range(3)],
                seconds=math.fsum(r["arms"][k]["seconds"] for r in records),
                peak_kib=max(r["arms"][k]["peak"] for r in records),
                warmup_seconds=math.fsum(
                    r["results"][k]["seconds"] for r in rows[:24] if k in r["results"]
                ),
            )
    return {"quarters": len(records), "slowest_case": slowest, "methods": summary}


def score():
    start = time.monotonic()
    grid, receipt = trial.pin()
    require(receipt == json.loads(trial.PLAN.read_text()), "Plan")
    sealed = json.loads((trial.ROOT / "seal.json").read_text())
    paths = {k: trial.ROOT / f"{k}-predictions.json" for k in grid}
    require(
        sealed
        == {
            "plan": digest(trial.PLAN),
            "hashes": {k: digest(path) for k, path in paths.items()},
        },
        "Seal",
    )
    results = {
        k: evaluate(grid[k], json.loads(path.read_text())) for k, path in paths.items()
    }
    require(
        max(r["slowest_case"] for r in results.values()) + time.monotonic() - start
        < 300,
        "Deadline",
    )
    return {"receipt": {**receipt, **sealed}, "results": results}


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
