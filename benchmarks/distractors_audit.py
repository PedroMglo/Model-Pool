"""Audit pair decisions against independently enumerated available translations."""

import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import adaptive_audit as previous
import distractors_trial as trial
from cascade_effect import predictions, read
from check import HERE, LOCK, digest, require
from paired import interval

from model_pool_mcp.qualification import seal

ALL = [*trial.study.ARMS, "defer_all"]
TRACKS = [("complete", "results"), ("missing", "stress")]


def classify(left, right, edges):
    sources, targets = set(left), set(right)
    require(len(left) == len(sources) and len(right) == len(targets), "Duplicate row")
    available = sources & targets
    links = {}
    assigned = set()
    for i, j in edges:
        require(
            type(i) is int
            and type(j) is int
            and 0 <= i < len(left)
            and 0 <= j < len(right)
            and left[i] not in links
            and right[j] not in assigned,
            "Invalid pair",
        )
        links[left[i]] = right[j]
        assigned.add(right[j])
    flags = {}
    for k in left:
        if k not in links:
            flags[k] = "deferred" if k in available else "withheld"
        elif k == links[k]:
            flags[k] = "correct"
        elif k in available:
            flags[k] = "wrong"
        else:
            flags[k] = "spurious"
    return flags, links


def counters(left, right, labels, links):
    c = Counter(labels.values())
    extras = set(right) - set(left)
    missing = set(left) - set(right)
    c["links_to_distractors"] = sum(v in extras for v in links.values())
    c["absent_to_distractors"] = sum(
        k in missing and v in extras for k, v in links.items()
    )
    c["loss"] = c["deferred"] + 10 * (c["wrong"] + c["spurious"])
    return c


def transitions(before, after):
    a, old = before
    b, new = after
    require(a.keys() == b.keys(), "Source drift")
    steps = Counter(f"{a[k]}_to_{b[k]}" for k in a)
    steps["changed_target"] = sum(old[k] != new[k] for k in old.keys() & new.keys())
    steps["net_cost"] = sum(
        (b[k] == "deferred")
        - (a[k] == "deferred")
        + 10 * ((b[k] in ("wrong", "spurious")) - (a[k] in ("wrong", "spurious")))
        for k in a
    )
    return steps


def report():
    path = HERE / "results/distractors.json"
    data = read(path)
    pin = read(trial.PLAN)
    with patch.multiple(
        trial.study, ROOT=trial.ROOT, NAMES=trial.NAMES, PRIOR=trial.PRIOR
    ):
        spec, items = trial.inventory()
    require(
        pin == data["receipt"]
        and pin["protocol"] == LOCK
        and spec == pin["sources"]
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["seal"] == seal({k: digest(trial.WORK / k / "seal") for k in items}),
        "Plan mismatch",
    )
    aggregate = {
        k: {arm: Counter() for arm in ALL}
        for k in ("results", "stress", "adding_distractors")
    }
    apps = {}
    for name, rows in items.items():
        folder = trial.WORK / name
        files = predictions(folder, trial.PLAN)["files"]
        observed = {}
        pairs = {}
        used = set()
        for (tag, key), (kind, i, left, right) in zip(
            TRACKS, trial.groups(rows), strict=True
        ):
            require(tag == kind, "View mismatch")
            group = data[key][name]
            seen = {}
            observed[key] = {}
            pairs[key] = {}
            for arm in ALL:
                edges = []
                if arm != "defer_all":
                    file = f"{name}-{tag}-{i}-{arm}.json"
                    seen[file] = files[file]
                    used.add(file)
                    record = read(folder / file)
                    require(not record.get("error"), "Failed batch")
                    edges = record["links"]
                labels, links = classify(left, right, edges)
                c = counters(left, right, labels, links)
                if arm != "defer_all":
                    r = group["methods"][arm]
                    require(
                        c["correct"] == r["correct"]
                        and c["wrong"] + c["spurious"] == r["false_links"]
                        and c["spurious"] == r["false_on_missing"]
                        and c["links_to_distractors"] == r["links_to_distractors"]
                        and c["absent_to_distractors"] == r["absent_to_distractors"]
                        and len(links) == r["accepted"]
                        and len(set(left) & set(right)) == r["targets"]
                        and all(
                            c["deferred"] + int(p) * (c["wrong"] + c["spurious"])
                            == value
                            for p, value in group["loss"][arm].items()
                        ),
                        "Accounting",
                    )
                else:
                    require(c["loss"] == group["defer_all"], "Available targets")
                observed[key][arm] = c
                aggregate[key][arm].update(c)
                pairs[key][arm] = (labels, links)
            require(seal(seen) == group["evidence"], "Group seal")
            with (
                patch.object(previous.study.runner, "groups", trial.groups),
                patch.object(previous.audit, "classify", classify),
            ):
                replay = previous.replay(folder, name, tag, rows, pin["selection"])
            require(
                all(replay["strata"][k] == v for k, v in group["tiers"].items()),
                "Replay",
            )
            observed[key + "_strata"] = replay["strata"]
            observed[key + "_projections"] = replay["projections"]
            observed[key + "_contrast"] = previous.summarize(pairs[key])["adaptive_vs"]
        require(used == set(files), "Extra prediction")
        observed["adding_distractors"] = {}
        for arm in ALL:
            delta = transitions(pairs["stress"][arm], pairs["results"][arm])
            require(
                delta["net_cost"]
                == observed["results"][arm]["loss"] - observed["stress"][arm]["loss"],
                "Delta",
            )
            observed["adding_distractors"][arm] = delta
            aggregate["adding_distractors"][arm].update(delta)
        apps[name] = observed
    aggregate["interval"] = {
        arm: interval(
            [
                (
                    name,
                    o["adding_distractors"][arm]["net_cost"],
                    spec[name]["counts"]["eligible"],
                )
                for name, o in apps.items()
            ]
        )
        for arm in ALL
    }
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(path),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "adaptive_audit.py",
                "cascade_effect.py",
                "link_cost_audit.py",
                "paired.py",
                "alert_cost.py",
            )
        },
        "scope": "Counterfactual from missing to padded lists. Positive cost change is worse. Same true targets. A spurious link uses an absent source. An unrelated target may also receive a valid source. Their intersection is counted once. Changed target compares linked source IDs in both views. Descriptive 95% resampling by application for cost change per eligible source. Projections are retrospective filters.",
        "applications": apps,
        "aggregate": aggregate,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
