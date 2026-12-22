"""Paired scoring and independent set-based recount of all precommitted alternatives."""

import json
from collections import defaultdict
from statistics import median

import balance_trial as trial
import center_audit as independent
import reciprocal_score as evaluate
from check import digest, require
from squad_context import read

from model_pool_mcp.qualification import seal


def recount(left, right, predictions):
    actions = {
        m: evaluate.actions(left, right, links) for m, links in predictions.items()
    }
    sets = {
        m: independent.outcome(left, right, links) for m, links in predictions.items()
    }
    for name, row in sets.items():
        stats = evaluate.measure(actions[name])
        require(
            stats["correct"] == len(row["correct"])
            and stats["wrong"] == len(row["wrong"])
            and stats["on_missing"] == len(row["missing"])
            and stats["skipped"] == len(row["omitted"])
            and stats["loss"] == 10 * len(row["wrong"]) + len(row["omitted"]),
            "Count mismatch",
        )
        if name != trial.PRIMARY:
            check = independent.contrast(sets[trial.PRIMARY], row)
            require(
                all(
                    check[k] == v
                    for k, v in evaluate.contrast(
                        actions[trial.PRIMARY], actions[name]
                    ).items()
                ),
                "Difference mismatch",
            )
    return actions


def issues(methods):
    r = methods[trial.PRIMARY]
    problems = []
    if not r["accepted"] or 50 * r["wrong"] > r["accepted"]:
        problems.append("precision")
    if 2 * r["accepted"] < r["sources"]:
        problems.append("coverage")
    if 2 * r["loss"] > r["sources"]:
        problems.append("loss")
    problems.extend(
        "vs_" + k
        for k, m in methods.items()
        if k != trial.PRIMARY and m["loss"] <= r["loss"]
    )
    return sorted(problems)


def score():
    pin = read(trial.PLAN)
    require(
        pin == trial.design()
        and read(trial.SEAL)
        == {"plan": digest(trial.PLAN), "output": digest(trial.PRED)},
        "Changed trial",
    )
    pred = read(trial.PRED)
    _, rows = trial.index.build.inventory()
    groups = list(trial.prior.groups(rows))
    require(seal(groups) == pin["partition"], "Partition")
    _, cost = trial.prior.index(rows)
    require(
        pred["index"] == cost
        and cost["elapsed"] <= 1200
        and all(
            c["analyze"] == 90
            and c["parity"] == 18
            and c["texts"] == 1440
            and 0 < c["peak_kib"] <= 3500 * 1024
            for c in cost["costs"].values()
        ),
        "Build summary",
    )
    cells = defaultdict(lambda: defaultdict(list))
    timings = defaultdict(list)
    for app, block, view, x, y in groups:
        packet = pred["outputs"].pop(f"{app}/{block}/{view}")
        require(
            set(packet["controls"]) == set(pin["controls"])
            and set(packet["arms"]) == set(pin["arms"] | pin["baselines"]),
            "Missing arms",
        )
        require(
            len(x) == len(y) == 80 and len(set(x) & set(y)) == pin["views"][view],
            "Overlap",
        )
        timings["controls_combined"].append(packet["control_seconds"])
        links = packet["controls"].copy()
        for name, result in packet["arms"].items():
            links[name] = result["links"]
            timings[name].append(result["seconds"])
        require(len(links) == 31, "Method collision")
        for name, values in recount(x, y, links).items():
            for source in (app, "all"):
                cells[f"{source}/{view}"][name].extend(values)
    require(
        not pred["outputs"]
        and len(cells) == 16
        and all(len(v) == 24 and 0 < min(v) <= max(v) <= 10 for v in timings.values()),
        "Outputs",
    )
    scores = {}
    for key, actions in cells.items():
        scores[key] = {
            "methods": {k: evaluate.measure(v) for k, v in actions.items()},
            "contrasts": {
                k: evaluate.contrast(actions[trial.PRIMARY], v)
                for k, v in actions.items()
                if k != trial.PRIMARY
            },
        }
    failures = {}
    for app in trial.index.APPS:
        for view in ("complete", "partial"):
            key = f"{app}/{view}"
            failures[key] = issues(scores[key]["methods"])
        key = f"{app}/disjoint"
        failures[key] = (
            ["false_links"] if scores[key]["methods"][trial.PRIMARY]["accepted"] else []
        )
    return {
        "plan": digest(trial.PLAN),
        "receipt": digest(trial.SEAL),
        "index": cost,
        "matching_ms": {
            k: {
                "p50": median(v) * 1000,
                "p95": sorted(v)[22] * 1000,
                "total": sum(v) * 1000,
            }
            for k, v in timings.items()
        },
        "primary": trial.PRIMARY,
        "cells": scores,
        "issues": failures,
        "passed": not any(failures.values()),
        "promotion": False,
        "scope": "Two 80-row blocks per application. Repeated sources across four overlap conditions. Hidden package identities for scoring only. Diagnostic consumer projections of the same installed MCP embeddings. Matching costs omit embedding and input preparation. Combined cost for seven legacy controls includes uncentered matrices. Not an independent critical verifier.",
    }


if __name__ == "__main__":
    with trial.index.study():
        print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
