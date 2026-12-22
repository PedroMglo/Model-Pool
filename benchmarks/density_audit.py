"""Independently recover field groups and marginal decisions from line indices."""

import json
from collections import Counter
from pathlib import Path

import density_trial as trial
from belebele_score import classify
from check import HERE, digest, require

ARMS = trial.d.ARMS
REPORT = HERE / "results/density.json"


def recover(fields):
    require(
        len(fields) == len({i for i, _ in fields}) == len({j for _, j in fields})
        and all(0 <= i < 128 and 0 <= j < 128 for i, j in fields),
        "Field range or repeat",
    )
    counts = Counter((i // 4, j // 4) for i, j in fields)
    return {edge for edge, n in counts.items() if n == 4}


def simulate(first, second):
    if len(first) < 4:
        return set(), False
    if len(first) == 32:
        return first, False
    by_source, by_target = Counter(), Counter()
    for i, j in first | second:
        by_source[i] += 1
        by_target[j] += 1
    return {
        (i, j) for i, j in first | second if by_source[i] == by_target[j] == 1
    }, True


def verify():
    read = trial.b.read
    report = read(REPORT)
    pin = read(trial.PLAN)
    batches, _, _, _ = trial.inventory()
    require(
        report["receipt"] == trial.receipt() == read(trial.WORK / "seal")
        and trial.b.seal(batches) == pin["partition"],
        "Snapshot",
    )
    costs = {}
    marginal = {}
    for view in trial.VIEWS:
        usage = costs[view] = {k: [] for k in ARMS}
        summary = marginal[view] = Counter()
        for i, batch in enumerate(batches):
            keys = batch["cases"][view]
            raw = read(trial.WORK / str(i))["cases"][view]
            methods = report["blocks"][view][i]["methods"]
            links = {}
            for arm in ARMS:
                row = raw[arm]
                links[arm] = recover(row["fields"])
                require(links[arm] == set(map(tuple, row["links"])), "Field agreement")
                usage[arm].append(
                    {k: row[k] for k in ("seconds", "steps", "loads", "peak")}
                )
            primary = ARMS[0] + "/selective"
            a, z = (links[arm] for arm in ARMS)
            links[primary], used = simulate(a, z)
            require(methods[primary]["two_calls"] == int(used), "Execution choice")
            decisions = {}
            for name, pairs in links.items():
                info, correct, errors = classify(*keys, pairs)
                require(all(methods[name][k] == v for k, v in info.items()), "Recount")
                decisions[name] = correct, errors
            base, wrong = decisions[ARMS[0]]
            hits, bad = decisions[primary]
            summary.update(
                added=len(hits - base),
                lost=len(base - hits),
                removed_false=len(wrong - bad),
                added_false=len(bad - wrong),
                calls=int(used),
                no_new_match=int(used and not (hits - base)),
            )
    return {
        "script": digest(Path(__file__)),
        "report": digest(REPORT),
        "charges": costs,
        "marginal": marginal,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True, allow_nan=False))
