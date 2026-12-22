"""Cross-check previous points and recount the incremental value of allowing pairs."""

import json
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import fmean

import tourism_long as trial
from check import HERE, digest, require
from squad_context import read
from tourism_score import losses

REPORT = HERE / "results/tourism-long.json"
PILOT = HERE / "results/tourism.json"


def audit():
    plan = trial.pin()
    report = read(REPORT)
    done = read(trial.DONE)
    pilot = read(PILOT)["receipt"]
    require(
        plan == read(trial.PLAN)
        and report["plan"] == digest(trial.PLAN) == done["plan"]
        and report["receipt"] == digest(trial.DONE)
        and pilot == read(trial.old.RECEIPT)
        and pilot["plan"] == plan["pilot"],
        "Receipt",
    )
    counts = {}
    for freq, keys in plan["subset"].items():
        p = plan["sources"][freq]["period"]
        path = trial.old.ROOT / f"{freq}.json"
        require(pilot["hashes"][freq] == digest(path), "Pilot predictions")
        previous = read(path)
        matches = 0
        totals = Counter()
        costs = {m: [] for m in trial.MODES}
        for key, seq in trial.old.m4.lines(
            trial.old.ROOT / f"{freq}.zip", f"tourism_{freq}_dataset.tsf"
        ):
            if key not in keys:
                continue
            path = trial.ROOT / f"{freq}-{key}.json"
            require(digest(path) == done["hashes"][path.name], "Changed predictions")
            arms = read(path)["results"]
            y = list(map(float, seq.split(",")[-(3 * p // 2) :]))
            errors = {}
            for m, steps in arms.items():
                if m != trial.DIRECT:
                    prior = previous[key]["results"][m]
                    matches += int(prior["point"] == steps[0]["point"])
                point = [v for r in steps for v in r["point"]]
                errors[m] = losses(y, point[p // 2 :])["smape"]
                costs[m].append(errors[m])
            team = errors[trial.old.PAIR]
            single = errors[trial.old.SINGLE]
            direct = errors[trial.DIRECT]
            totals["wins_over_single"] += team < single
            totals["wins_over_direct"] += team < direct
            totals["wins_over_both"] += team < min(single, direct)
            totals["loses_to_both"] += team > max(single, direct)
            totals["unique_best"] += all(
                team < v for m, v in errors.items() if m != trial.old.PAIR
            )
            totals["always_single"] += all(
                len(s["selected"]) == 1 for s in arms[trial.old.PAIR]
            )
        result = report["results"][freq]
        for m, v in costs.items():
            require(
                len(v) == len(keys)
                and isclose(
                    fmean(v), result["methods"][m]["smape_unseen"], rel_tol=1e-12
                ),
                "Metric recount",
            )
        counts[freq] = {
            "pilot_points_equal": matches,
            "pilot_checked": len(keys) * len(trial.old.MODES),
            **totals,
        }
    return {
        "script": digest(Path(__file__)),
        "helper": digest(HERE / "tourism_score.py"),
        "pilot": digest(PILOT),
        "report": digest(REPORT),
        "counts": counts,
        "scope": "Strict comparisons over the final 18 months. Ties are not wins. Diagnostic only.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
