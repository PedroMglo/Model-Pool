"""Descriptive stress tests on the sealed aggregates, without fitting any policy."""

import json
from pathlib import Path
from statistics import fmean

from check import HERE, digest, require
from duo_score import NAMES, PAIR, SINGLE

INPUT = HERE / "results/eu26.json"
YEARS = tuple(range(2018, 2026))


def compare(methods, allowed, candidate, controls):
    improvements = []
    wins = ties = 0
    for series in methods:

        def mae(k, series=series):
            return fmean(
                loss
                for year, loss in zip(YEARS, series[k]["annual"], strict=True)
                if year in allowed
            )

        a = mae(candidate)
        z = min(map(mae, controls))
        wins += a < z
        ties += a == z
        if z > 0:
            improvements.append(100 * (1 - a / z))
    return {
        "wins": wins,
        "ties": ties,
        "losses": len(methods) - wins - ties,
        "relative_n": len(improvements),
        "saved_percent": fmean(improvements) if improvements else None,
    }


def score():
    data = json.loads(INPUT.read_text())
    require(data["receipt"]["plan"] == digest(HERE / "eu26-plan.json"), "Plan")
    summary = {}
    groups = {
        "all": YEARS,
        "without_2020_2021": [y for y in YEARS if y not in (2020, 2021)],
        **{f"without_{year}": [y for y in YEARS if y != year] for year in YEARS},
    }
    for source, r in data["summary"].items():
        methods = [
            v["methods"]
            for k, v in data["results"].items()
            if k.startswith(source + "-")
        ]
        require(len(methods) == r["countries"], "Cohort")
        summary[source] = {}
        for name, (team, controls) in {
            "pair_vs_single": (PAIR, [SINGLE]),
            "pair_vs_default": (PAIR, ["rolling"]),
            "pair_vs_best_observed_single": (PAIR, NAMES),
            "fixed_vs_fixed": ("fixed_pair", ["fixed_single"]),
            "fixed_vs_default": ("fixed_pair", ["rolling"]),
            "fixed_vs_best_observed_single": ("fixed_pair", NAMES),
        }.items():
            summary[source][name] = {
                k: compare(methods, allowed, team, controls)
                for k, allowed in groups.items()
            }
    return {
        "adapter": digest(Path(__file__)),
        "input": digest(INPUT),
        "results": summary,
        "scope": "Post hoc. Omit test years only when scoring. The historical inputs and selections stay untouched. Best observed individual is an oracle within each series and retained set of years. No promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
