"""Independently recount the catalog links and marginal wins from sealed predictions."""

import json
from collections import defaultdict
from pathlib import Path

import center_records as records
import center_transfer as trial
from check import HERE, digest, require
from squad_context import read


def outcome(left, right, edges):
    """Use sets of hidden reference pairs, without the primary scoring code."""
    forward = dict(edges)
    require(
        len(forward) == len(edges) == len(set(forward.values()))
        and all(
            type(i) is int
            and 0 <= i < len(left)
            and type(j) is int
            and 0 <= j < len(right)
            for i, j in edges
        ),
        "Non-bijective links",
    )
    predictions = {left[i]: right[j] for i, j in edges}
    common = set(left).intersection(right)
    correct = {k for k, v in predictions.items() if k == v}
    wrong = set(predictions) - correct
    return {
        "correct": correct,
        "wrong": wrong,
        "missing": wrong - common,
        "omitted": common - predictions.keys(),
    }


def contrast(candidate, other):
    return {
        "gained": len(candidate["correct"] - other["correct"]),
        "lost": len(other["correct"] - candidate["correct"]),
        "introduced": len(candidate["wrong"] - other["wrong"]),
        "avoided": len(other["wrong"] - candidate["wrong"]),
        "shared_wrong_sources": len(candidate["wrong"] & other["wrong"]),
    }


def check_cell(groups, report):
    methods = report["methods"]
    require(set(groups) == set(methods), "Incomplete alternatives")
    for name, row in groups.items():
        stats = methods[name]
        correct, wrong, skipped = map(
            len, (row["correct"], row["wrong"], row["omitted"])
        )
        require(
            stats["correct"] == correct
            and stats["wrong"] == wrong
            and stats["accepted"] == correct + wrong
            and stats["skipped"] == skipped
            and stats["on_missing"] == len(row["missing"])
            and stats["loss"] == 10 * wrong + skipped,
            "Counts differ",
        )
    primary = records.PRIMARY
    stats = methods[primary]
    blockers = list(report["gates"][primary])
    if stats["loss"] >= stats["available"]:
        blockers.append("defer")
    singles = ["e5-small", "paraphrase-minilm", primary, "paraphrase-minilm-centered"]
    supported = set().union(*(groups[k]["correct"] for k in singles))
    return {
        "blockers": blockers,
        "centered_vs": {
            name: contrast(groups[primary], r)
            for name, r in groups.items()
            if name != primary
        },
        "teams": {
            name: {
                "exclusive_correct": len(r["correct"] - supported),
                "vs_centered": contrast(r, groups[primary]),
            }
            for name, r in groups.items()
            if name not in singles and name != "lexical"
        },
        "loss_controls_not_beaten": [
            name
            for name in sorted(methods)
            if name != primary and methods[name]["loss"] <= stats["loss"]
        ],
        "loads": {
            name: sum(s["loads"] for s in rows)
            for name, rows in report["costs"].items()
        },
    }


def audit():
    pin = trial.pin()
    data = read(records.OUTPUT)
    rows = records.records()
    require(
        pin == read(records.PLAN)
        and pin["primary"] == records.PRIMARY
        and data["receipt"] == read(trial.WORK / "seal"),
        "Identity",
    )
    _, _, cases = trial.inventory()
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    seen = defaultdict(set)
    for i, ((app, _, view, left, right), sha) in enumerate(
        zip(cases, data["receipt"]["files"], strict=True)
    ):
        file = trial.WORK / f"{i}.json"
        require(
            digest(file) == sha and not seen[app, view].intersection(left),
            "Changed or repeated case",
        )
        seen[app, view].update(left)
        for arm, result in read(file)["outputs"].items():
            for kind, values in outcome(left, right, result["links"]).items():
                groups[app, view][arm][kind].update(values)
    cells = {}
    for app in records.APPS:
        require(
            seen[app, "complete"] == seen[app, "partial"]
            and len(seen[app, "complete"]) == 160,
            "Paired views",
        )
        cells[app] = {
            v: check_cell(groups[app, v], data["results"][app][v]) for v in pin["views"]
        }
    return {
        "adapter": digest(Path(__file__)),
        "records_adapter": digest(HERE / "center_records.py"),
        "report": digest(records.OUTPUT),
        "plan": digest(records.PLAN),
        "records": sorted(r.key for r in rows),
        "primary": pin["primary"],
        "applications": cells,
        "passed": all(
            not row["blockers"] for views in cells.values() for row in views.values()
        ),
        "promotion": False,
        "scope": "Strict comparisons per application and paired view. Team-only successes beat all four single encoder settings. Shared mistakes refer to source identity, not necessarily the same proposed target.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
