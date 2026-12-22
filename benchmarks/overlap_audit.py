"""Independently classify each sealed source and check both guard decisions."""

import json
from collections import Counter
from pathlib import Path

import distractors_audit as audit
import overlap_restart as recovery
import overlap_trial as trial
from cascade_effect import contrast, predictions, read
from check import HERE, LOCK, digest, require
from link_cost_audit import pairs as split_pairs
from paired import interval

from model_pool_mcp.qualification import seal


def inspect(group, left, right, records):
    require(set(records) == set(group["methods"]) == set(trial.ARMS), "Missing arm")
    counts, decisions = {}, {}
    for arm in [*records, "defer_all"]:
        raw = records.get(arm, {"links": []})
        require(not raw.get("error"), "Failed prediction")
        labels, links = audit.classify(left, right, raw["links"])
        decisions[arm] = labels, links
        c = counts[arm] = audit.counters(left, right, labels, links)
        if arm == "defer_all":
            require(c["loss"] == group[arm], "Wrong number available")
            continue
        row = group["methods"][arm]
        require(
            row["accepted"] == len(links)
            and row["targets"] == len(set(left) & set(right))
            and row["correct"] == c["correct"]
            and row["false_links"] == c["wrong"] + c["spurious"]
            and row["false_on_missing"] == c["spurious"]
            and row["loss"] == c["loss"]
            and row["abstention"] == raw.get("abstention")
            and row["support"] == raw.get("support"),
            "Prediction mismatch",
        )
    baseline, guarded = decisions["adaptive"], decisions["guarded"]
    require(guarded[1].items() <= baseline[1].items(), "New pairing")
    delta = audit.transitions(baseline, guarded)
    dropped = len(baseline[1]) - len(guarded[1])
    require(
        group["effect"]
        == {
            "withheld": dropped,
            "lost_correct": delta["correct_to_deferred"],
            "avoided_wrong": delta["wrong_to_deferred"] + delta["spurious_to_withheld"],
            "avoided_on_missing": delta["spurious_to_withheld"],
            "loss_change": delta["net_cost"],
        },
        "Incorrect marginal effect",
    )
    common = len(decisions["consensus"][1])
    minimum = max(3, -(-max(len(left), len(right)) // 8))
    guard = records["guarded"]
    if common < minimum:
        require(
            not guarded[1]
            and guard.get("abstention") == "insufficient_alignment_support",
            "Unsupported block",
        )
    elif guarded[1]:
        require(
            guard["support"]
            == {"observed": common, "required": minimum, "rejected": dropped},
            "Wrong guard counts",
        )
    else:
        require(guard.get("abstention") == "ambiguous_alignment", "Wrong abstention")
    pairs = {k: split_pairs(d[1]) for k, d in decisions.items()}
    return {
        "methods": counts,
        "change": delta,
        "strict": common,
        "required": minimum,
        "guarded_vs": {
            k: contrast(pairs["guarded"], other)
            for k, other in pairs.items()
            if k != "guarded"
        },
    }


def report():
    path = HERE / "results/overlap.json"
    data = read(path)
    pin = read(trial.PLAN)
    spec, items = trial.inventory()
    require(
        pin == data["receipt"]
        and pin["protocol"] == LOCK
        and spec == pin["sources"]
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["seal"] == seal({k: digest(trial.WORK / k / "seal") for k in items}),
        "Plan mismatch",
    )
    views = ("partial", "disjoint")
    apps = {tag: {} for tag in views}
    aggregate = {
        tag: {
            "methods": {a: Counter() for a in [*trial.ARMS, "defer_all"]},
            "change": Counter(),
            "guarded_vs": {
                a: Counter() for a in [*trial.ARMS, "defer_all"] if a != "guarded"
            },
        }
        for tag in views
    }
    for name, rows in items.items():
        folder = trial.WORK / name
        files = predictions(folder, trial.PLAN)["files"]
        used = set()
        for tag, i, left, right in trial.groups(rows):
            group = data[tag][name]
            names = {a: f"{name}-{tag}-{i}-{a}.json" for a in trial.ARMS}
            used.update(names.values())
            require(
                group["evidence"] == seal({f: files[f] for f in names.values()}),
                "Evidence",
            )
            entry = inspect(
                group, left, right, {a: read(folder / f) for a, f in names.items()}
            )
            apps[tag][name] = entry
            aggregate[tag]["change"].update(entry["change"])
            for arm, c in entry["guarded_vs"].items():
                aggregate[tag]["guarded_vs"][arm].update(c)
            for arm, c in entry["methods"].items():
                aggregate[tag]["methods"][arm].update(c)
        require(used == set(files), "Unexpected prediction")
    for tag in views:
        aggregate[tag]["loss_change_interval"] = interval(
            [
                (app, entry["change"]["net_cost"], spec[app]["views"][tag]["sources"])
                for app, entry in apps[tag].items()
            ]
        )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("distractors_audit.py", "link_cost_audit.py", "paired.py")
        },
        "source": digest(path),
        "scope": "Per-source transitions from adaptive to guarded. Descriptive 95% resampling by application for change in loss per source. Negative is better. Views overlap. No precision estimate for zero accepted pairs.",
        "applications": apps,
        "aggregate": aggregate,
    }


if __name__ == "__main__":
    with recovery.restart():
        print(json.dumps(report(), indent=2, allow_nan=False))
