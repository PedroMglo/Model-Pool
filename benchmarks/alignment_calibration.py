"""Recover link strata from two sealed development studies, without inference."""

import json
from collections import defaultdict
from pathlib import Path

import assignment_trial as first
import link_cost_trial as second
from check import HERE, LOCK, digest, require

TIERS = ("consensus", "anchor", "assignment", "corroborated", "center_only")
ENCODERS = ("e5-small", "paraphrase-minilm")


def read(path):
    return json.loads(path.read_text())


def limit(correct, wrong):
    """Minimum recorded precision, then charge one extra possible error."""
    if 100 * correct < 98 * (correct + wrong):
        return 0
    return correct // (wrong + 1)


def profile(counts):
    limits = {}
    for tier in TIERS:
        limits[tier] = min(
            limit(
                *(
                    sum(v[tier][k] for name, v in counts.items() if name != held)
                    for k in ("correct", "wrong")
                )
            )
            for held in counts
        )
    return limits


def strata(confirmed, first_pass, anchors, cascade, assignment):
    require(
        confirmed <= anchors <= first_pass and anchors <= cascade & assignment,
        "Invalid anchor",
    )
    candidates = (first_pass & cascade) - assignment
    # A rejected global proposal must not free a competing endpoint.
    rows = {i for i, _ in assignment}
    cols = {j for _, j in assignment}
    retained = {(i, j) for i, j in candidates if i not in rows and j not in cols}
    return {
        "consensus": confirmed,
        "anchor": anchors - confirmed,
        "assignment": assignment - anchors,
        "corroborated": retained,
        "center_only": cascade - assignment - first_pass,
    }


def observations(trial, title):
    pin = read(trial.PLAN)
    path = HERE / "results" / f"{title}.json"
    report = read(path)
    seal = trial.WORK / "seal"
    signed = read(seal)
    sources, items = trial.inventory()
    require(
        report["receipt"] == pin
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and report["seal"] == digest(seal)
        and signed["plan"] == digest(trial.PLAN)
        and sources == pin["sources"],
        "Study drift",
    )
    for name, rows in items.items():
        seen = defaultdict(dict)
        for tag, i, left, right in first.groups(rows):
            predictions = {}
            for arm in ("consensus", "e5-small", "cascade", "assignment"):
                file = trial.WORK / f"{name}-{tag}-{i}-{arm}.json"
                require(signed["files"][file.name] == digest(file), "Prediction drift")
                r = read(file)
                require(not r.get("error"), "Unobserved batch")
                predictions[arm] = set(map(tuple, r["links"]))
                if arm in ("cascade", "assignment"):
                    require(
                        r["review"]["reason"] == "reviewed", "Missing second encoder"
                    )
                    base = predictions[arm] - set(map(tuple, r["added"]))
                    if arm == "cascade":
                        anchors = base
                    else:
                        require(anchors == base, "Different anchor sets")
            groups = strata(
                predictions["consensus"],
                predictions["e5-small"],
                anchors,
                predictions["cascade"],
                predictions["assignment"],
            )
            for tier, edges in groups.items():
                for x, y in edges:
                    src = left[x]
                    seen[tier][src] = seen[tier].get(src, True) and src == right[y]
        yield (
            name,
            {
                tier: {
                    "correct": sum(seen[tier].values()),
                    "wrong": len(seen[tier]) - sum(seen[tier].values()),
                }
                for tier in TIERS
            },
        )


def build():
    counts = dict(observations(first, "assignment"))
    counts.update(observations(second, "link-cost"))
    revisions = read(first.PLAN)["models"]
    require(
        len(counts) == 6
        and revisions == read(second.PLAN)["models"]
        and set(revisions) == set(ENCODERS),
        "Calibration scope",
    )
    return {
        "version": 1,
        "status": "experimental",
        "scope": "EN to PT software messages",
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inputs": {
            p: digest(HERE / "results" / p)
            for p in ("assignment.json", "link-cost.json")
        },
        "encoders": [[key, revisions[key]] for key in ENCODERS],
        "method": "Count a source once per tier across complete and missing views. Any false link in that tier counts as an error. Omit one application at a time. In each remaining set require measured precision >= 98%, then charge one extra possible error. Cap each error price at the smallest floor(correct / (wrong + 1)). No confidence or independence claim.",
        "counts": counts,
        "max_error_cost": profile(counts),
    }


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, sort_keys=True))
