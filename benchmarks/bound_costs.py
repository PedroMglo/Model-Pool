"""Descriptive timing by path after the paired run. No extrapolation."""

import json
from statistics import median

import bound_online as trial
from check import HERE, digest, require
from squad_context import read
from title_rank import checked


def report():
    path = HERE / "results/bound-online.json"
    baseline = read(path)
    require(baseline == trial.report(), "Check paired observations first")
    stamp = checked(trial.ROOT / "seal", baseline["seal"])
    rows = [
        checked(trial.ROOT / f"{i}.json", value)["results"]
        for i, value in enumerate(stamp["hashes"])
    ]
    groups = {}
    for skip, name in [(True, "withhold"), (False, "continue")]:
        cases = [x for x in rows if (x["bounded"]["bound"]["bound"] < 8) == skip]
        delta = [1000 * (x["bounded"]["seconds"] - x["full"]["seconds"]) for x in cases]
        controls = [1000 * x["bounded"]["bound"]["seconds"] for x in cases]
        groups[name] = {
            "n": len(cases),
            "check_median_ms": median(controls),
            "check_sum_ms": sum(controls),
            "slower": sum(d > 0 for d in delta),
            "paired_delta_median_ms": median(delta),
            "paired_delta_sum_ms": sum(delta),
        }
    require(
        groups["withhold"]["n"] == baseline["saved"]["loads"]
        and abs(
            sum(r["paired_delta_sum_ms"] for r in groups.values())
            + baseline["saved"]["total_ms"]
        )
        < 1e-5,
        "Paired sum",
    )
    return {
        "source": digest(path),
        "adapter": digest(HERE / "bound_costs.py"),
        "groups": groups,
        "scope": "Post hoc. Bounded minus full for the same query. Check cost includes preview, analyze and local validation. All service times exclude indexing. No new cases or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
