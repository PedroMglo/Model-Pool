"""Descriptive selective risk after prediction sealing. No model or policy writes."""

import json
from collections import Counter
from pathlib import Path

import energy_transfer as trial
from check import HERE, LOCK, digest, require

METHODS = ("all", "stable", "stable_and_two_predictors", "stable_and_unanimous")


def screen(decisions):
    main = decisions["5"]
    flags = [decisions[k]["alert"] for k in ("1", "5", "20")]
    stable = flags == sorted(flags)
    predictors = [main["flags"][name] for name in ("analog", "level_transfer")]
    require(
        all(type(s) is bool for s in [*flags, *main["flags"].values()]), "Signal type"
    )
    return {
        "all": True,
        "stable": stable,
        "stable_and_two_predictors": stable and predictors == [main["alert"]] * 2,
        "stable_and_unanimous": stable
        and set(main["flags"].values()) == {main["alert"]},
    }


def classify(source, grid, hashes):
    totals = {
        k: Counter(
            tp=0, tn=0, fp=0, fn=0, review_positive=0, review_negative=0, failed=0
        )
        for k in METHODS
    }
    for name in trial.SOURCES[source]["series"]:
        seq = grid[name]
        cap = trial.threshold(seq)
        for i, t in enumerate(trial.starts(seq)):
            path = trial.WORK / f"{name}-{i}.json"
            require(digest(path) == hashes[path.name], "Changed predictions")
            current = json.loads(path.read_text())["rows"]["capacity_alert"]
            if "error" in current:
                for r in totals.values():
                    r["failed"] += 1
                continue
            decisions = current["decisions"]
            keep = screen(decisions)
            positive = max(seq[t : t + trial.STEP]) > cap
            alarm = decisions["5"]["alert"]
            for key, apply in keep.items():
                if apply:
                    outcome = (
                        ("tp" if positive else "fp")
                        if alarm
                        else ("fn" if positive else "tn")
                    )
                else:
                    outcome = "review_positive" if positive else "review_negative"
                totals[key][outcome] += 1
    for r in totals.values():
        n = sum(r.values())
        r["eligible"] = n
        accepted = r["tn"] + r["tp"] + r["fn"] + r["fp"]
        alarms = r["tp"] + r["fp"]
        r["decided_fraction"] = accepted / n
        r["alerts_per_horizon"] = alarms / n
        r["precision"] = r["tp"] / alarms if alarms else None
        r["accuracy_on_decided"] = (r["tn"] + r["tp"]) / accepted if accepted else None
        events = r["tp"] + r["fn"] + r["review_positive"]
        r["events_covered"] = r["tp"] / events if events else None
    return totals


def report():
    path = HERE / "results/energy-transfer.json"
    d = json.loads(path.read_text())
    plan = json.loads(trial.PLAN.read_text())
    proof = trial.WORK / "seal"
    receipt = json.loads(proof.read_text())
    require(
        plan == d["receipt"]
        and plan["lock"] == LOCK
        and plan["helpers"]["energy_transfer.py"] == digest(Path(trial.__file__))
        and d["sealed"] == digest(proof)
        and receipt["plan"] == digest(trial.PLAN),
        "Frozen trial",
    )
    grid = trial.load()
    return {
        "protocol": LOCK,
        "source": digest(path),
        "adapter": digest(Path(__file__)),
        "scope": "Secondary analysis, primary miss price five. Keep price-monotone decisions, then also require agreement with both peak specialists or every supplied rule. Count rejected positive and negative outcomes explicitly. No credit for review. These correlated rules do not provide independent verification.",
        "results": {k: classify(k, grid, receipt["hashes"]) for k in trial.SOURCES},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
