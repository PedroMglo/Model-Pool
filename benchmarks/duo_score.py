"""Audit seasonal selection from sealed point forecasts and published series."""

import json
import math
import time
from collections import Counter
from itertools import combinations
from statistics import fmean, median

import duo_trial as trial
from check import HERE, digest, require
from horizon_score import band_score
from paired import paired

RESULT = HERE / "results/duo.json"
NAMES = ("last", "seasonal_naive", "seasonal_median", "level_transfer")
PAIR = "seasonal_pair"
SINGLE = "seasonal_single"


def proposals(seq, p, t):
    h = p // 2
    seasons = [seq[t - n * p : t - n * p + h] for n in (1, 2, 3)]
    before = t - max(1, p // 8)
    delta = median(
        x - y for x, y in zip(seq[before:t], seq[before - p : t - p], strict=True)
    )
    paths = {
        "last": [seq[t - 1]] * h,
        "seasonal_naive": seasons[0],
        "seasonal_median": [sorted(v)[1] for v in zip(*seasons, strict=True)],
        "level_transfer": [v + delta for v in seasons[0]],
    }
    for a, b in combinations(NAMES, 2):
        paths[a + "+" + b] = [fmean(v) for v in zip(paths[a], paths[b], strict=True)]
    return paths


def choose(history, *, pair=True, omit=None):
    require(len(history) == 12, "History")
    allowed = [k for k in NAMES if k != omit]
    avg = {k: fmean(s[k] for s in history) for k in history[0]}
    best = min(allowed, key=avg.get)
    trials = {}
    if pair and avg[best] > 0:
        for a, b in combinations(allowed, 2):
            k = a + "+" + b
            wins = sum(row[k] < row[best] for row in history)
            trials[k] = {"mae": avg[k], "wins": wins}
            if wins > 6:
                allowed.append(k)
    return min(allowed, key=avg.get), best, trials


def audit_arm(r, paths, decision, previous, p):
    winner, best, pairs = decision
    d = r["selection"]
    require(
        r["point"] == paths[winner]
        and d["selected"] == winner.split("+")
        and d["best_single"] == best
        and d["pairs"] == pairs
        and r["method"] == ("weighted_ensemble" if "+" in winner else winner)
        and d["origins"] == list(range(12 * p, 18 * p, p // 2))
        and d["prior_choices"] == [name.split("+") for name, _ in previous],
        "Selection",
    )
    for x, bounds, errors in zip(
        r["point"], r["band"], zip(*(v for _, v in previous), strict=True), strict=True
    ):
        radius = sorted(errors)[-2]
        require(bounds == [x - radius, x + radius], "Band replay")


def replay(seq, p, rows):
    h = p // 2
    require(
        len(seq) == 26 * p and [r["t"] for r in rows] == list(range(18 * p, 26 * p, h)),
        "Population",
    )
    history = []
    previous = {k: [] for k in (PAIR, SINGLE)}
    out = []
    for j, t in enumerate(range(6 * p, 26 * p, h)):
        paths = proposals(seq, p, t)
        if j >= 12:
            decisions = {
                mode: choose(history[-12:], pair=mode == PAIR) for mode in previous
            }
        if j >= 24:
            item = rows[j - 24]
            arms = item["results"]
            require(
                0 < item["elapsed"] <= 300 and set(arms) == set(trial.MODES), "Arms"
            )
            for mode, r in arms.items():
                require(
                    r["parity"] == [True] * (3 if j in (24, 39) else 2)
                    and len(r["point"]) == len(r["band"]) == h
                    and 0 < r["seconds"] <= 60
                    and 0 < r["peak"] <= 1024**2,
                    "Resources",
                )
                if mode in previous:
                    audit_arm(r, paths, decisions[mode], previous[mode][-12:], p)
            comparisons = {k: paths[k] for k in NAMES}
            for k in NAMES:
                choice = choose(history[-12:], omit=k)[0]
                comparisons["without_" + k] = paths[choice]
            comparisons.update({k: v["point"] for k, v in arms.items()})
        actual = seq[t : t + h]
        errors = {
            k: [abs(y - x) for x, y in zip(path, actual, strict=True)]
            for k, path in paths.items()
        }
        history.append({k: fmean(v) for k, v in errors.items()})
        if j >= 12:
            for mode, (name, _, _) in decisions.items():
                previous[mode].append((name, errors[name]))
        if j >= 24:
            mae = {
                k: fmean(abs(y - x) for x, y in zip(v, actual, strict=True))
                for k, v in comparisons.items()
            }
            out.append(
                {
                    "year": 2000 + t // p,
                    "mae": mae,
                    "selection": decisions[PAIR][0],
                    "single": decisions[SINGLE][0],
                    "actual": actual,
                    "arms": arms,
                }
            )
    return out


def evaluate(seq, p, rows):
    records = replay(seq, p, rows)
    summary = {}
    for mode in records[0]["mae"]:
        result = {"mae": fmean(r["mae"][mode] for r in records)}
        if mode != PAIR:
            result["saved_by_pair"] = paired(
                [(r["year"], r["mae"][PAIR], r["mae"][mode]) for r in records]
            )
        if mode in trial.MODES:
            observations = [
                list(zip(r["actual"], r["arms"][mode]["band"], strict=True))
                for r in records
            ]
            seconds = sorted(r["arms"][mode]["seconds"] for r in records)
            result.update(
                band=band_score([v for q in observations for v in q]),
                by_lead=[
                    band_score([q[i] for q in observations]) for i in range(p // 2)
                ],
                simultaneous=sum(
                    all(lo <= y <= hi for y, (lo, hi) in q) for q in observations
                ),
                resources={
                    "p50_ms": median(seconds) * 1000,
                    "p95_ms": seconds[-1] * 1000,
                    "total_ms": math.fsum(seconds) * 1000,
                    "max_rss_kib": max(r["arms"][mode]["peak"] for r in records),
                },
            )
        summary[mode] = result
    return {
        "period": p,
        "cases": len(records),
        "slowest_case": max(r["elapsed"] for r in rows),
        "pairs": dict(Counter(r["selection"] for r in records)),
        "singles": dict(Counter(r["single"] for r in records)),
        "methods": summary,
    }


def score():
    start = time.monotonic()
    grid, receipt = trial.pin()
    require(receipt == json.loads(trial.PLAN.read_text()), "Plan")
    sealed = json.loads((trial.WORK / "seal.json").read_text())
    paths = {k: trial.WORK / (k + ".json") for k in grid}
    require(
        sealed["plan"] == digest(trial.PLAN)
        and sealed["hashes"] == {k: digest(f) for k, f in paths.items()}
        and 0 <= sealed["setup"] < 300,
        "Seal",
    )
    require(
        not any(
            k in (trial.ROOT / "server.log").read_text()
            for k in ("duo_private_711", str(trial.ROOT))
        ),
        "Log disclosure",
    )
    results = {
        name: evaluate(seq, p, json.loads(paths[name].read_text()))
        for name, (p, seq) in grid.items()
    }
    require(
        max(r["slowest_case"] for r in results.values())
        + sealed["setup"]
        + time.monotonic()
        - start
        < 300,
        "Budget",
    )
    return {"receipt": sealed, "results": results}


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
