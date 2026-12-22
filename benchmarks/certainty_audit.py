"""Independently count errors, omissions and each method's paired changes."""

import json
from collections import Counter
from pathlib import Path

import certainty_trial as study
import distractors_audit as audit
import overlap_audit as previous
from cascade_effect import contrast, predictions, read
from check import HERE, LOCK, digest, require
from link_cost_audit import pairs
from paired import interval

from model_pool_mcp.qualification import seal


def inspect(group, left, right, records):
    result = previous.inspect(group, left, right, records)
    labels = {k: audit.classify(left, right, r["links"]) for k, r in records.items()}
    old = labels["guarded"]
    new = labels["margin"]
    require(new[1].items() <= old[1].items(), "Unexpected margin pairing")
    delta = audit.transitions(old, new)
    lost = delta["correct_to_deferred"]
    missing = delta["spurious_to_withheld"]
    require(
        group["margin_effect"]
        == {
            "withheld": len(old[1]) - len(new[1]),
            "lost_correct": lost,
            "avoided_wrong": delta["wrong_to_deferred"] + missing,
            "avoided_on_missing": missing,
            "loss_change": delta["net_cost"],
        },
        "Incorrect margin effect",
    )
    labels["defer_all"] = audit.classify(left, right, [])
    result["margin_change"] = delta
    result["margin_vs"] = {
        k: contrast(pairs(new[1]), pairs(v[1]))
        for k, v in labels.items()
        if k != "margin"
    }
    return result


def report():
    path = HERE / "results/certainty.json"
    data = read(path)
    pin = read(study.PLAN)
    trial = study.trial
    spec, items = trial.inventory()
    require(
        pin == data["receipt"]
        and pin["protocol"] == LOCK
        and spec == pin["sources"]
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["seal"] == seal({k: digest(study.WORK / k / "seal") for k in items}),
        "Alignment evidence",
    )
    applications = {k: {} for k in ("partial", "disjoint")}
    for name, rows in items.items():
        folder = study.WORK / name
        files = predictions(folder, study.PLAN)["files"]
        used = set()
        for tag, i, left, right in trial.groups(rows):
            group = data[tag][name]
            names = {a: f"{name}-{tag}-{i}-{a}.json" for a in study.ARMS}
            used.update(names.values())
            require(
                group["evidence"] == seal({f: files[f] for f in names.values()}),
                "Evidence",
            )
            records = {arm: read(folder / f) for arm, f in names.items()}
            applications[tag][name] = inspect(group, left, right, records)
        require(used == set(files), "Extra prediction")
    aggregate = {}
    for tag, apps in applications.items():
        methods = {}
        for arm in [*study.ARMS, "defer_all"]:
            counts = Counter()
            for group in apps.values():
                counts.update(group["methods"][arm])
            methods[arm] = counts
        comparisons = {}
        for arm in sorted(methods.keys() - {"margin"}):
            changes = Counter()
            for group in apps.values():
                changes.update(group["margin_vs"][arm])
            comparisons[arm] = {
                "events": changes,
                "loss_change_interval": interval(
                    [
                        (
                            name,
                            g["methods"]["margin"]["loss"] - g["methods"][arm]["loss"],
                            spec[name]["views"][tag]["sources"],
                        )
                        for name, g in apps.items()
                    ]
                ),
            }
        aggregate[tag] = {"methods": methods, "comparisons": comparisons}
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "overlap_audit.py",
                "distractors_audit.py",
                "cascade_effect.py",
                "link_cost_audit.py",
                "paired.py",
            )
        },
        "source": digest(path),
        "scope": "Paired decisions. Negative loss change favors margin. Descriptive 95% resampling of three applications. Views overlap and must stay separate. No precision estimate without accepted pairs.",
        "applications": applications,
        "aggregate": aggregate,
    }


if __name__ == "__main__":
    with study.setup():
        print(json.dumps(report(), indent=2, allow_nan=False))
