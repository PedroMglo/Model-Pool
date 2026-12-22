"""Paired losses by application, with a second recount from identifier sets."""

import json
from collections import Counter, defaultdict
from statistics import median

import anchor_trial as t
import center_audit as independent
import reciprocal_score as evaluate
from check import digest, require
from squad_context import read

from model_pool_mcp.qualification import seal


def assess(actions, primary=t.PRIMARY):
    methods = {k: evaluate.measure(v) for k, v in actions.items()}
    gains = {
        k: evaluate.contrast(actions[primary], v)
        for k, v in actions.items()
        if k != primary
    }
    return {"methods": methods, "contrasts": gains}


def issues(cell):
    methods = cell["methods"]
    r = methods[t.PRIMARY]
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
        if k != t.PRIMARY and m["loss"] <= r["loss"]
    )
    return problems


def recount(left, right, predictions):
    actions = {
        m: evaluate.actions(left, right, links) for m, links in predictions.items()
    }
    via_sets = {
        m: independent.outcome(left, right, links) for m, links in predictions.items()
    }
    totals = assess(actions)
    for name, row in via_sets.items():
        stats = totals["methods"][name]
        require(
            stats["correct"] == len(row["correct"])
            and stats["wrong"] == len(row["wrong"])
            and stats["on_missing"] == len(row["missing"])
            and stats["skipped"] == len(row["omitted"])
            and stats["loss"] == 10 * len(row["wrong"]) + len(row["omitted"]),
            "Count discrepancy",
        )
        if name != t.PRIMARY:
            check = independent.contrast(via_sets[t.PRIMARY], row)
            require(
                all(check[k] == v for k, v in totals["contrasts"][name].items()),
                "Unpaired contrast",
            )
    return actions


def score():
    pin = read(t.PLAN)
    require(
        pin == t.design()
        and read(t.SEAL) == {"plan": digest(t.PLAN), "output": digest(t.PRED)},
        "Changed trial",
    )
    pred = read(t.PRED)
    _, rows = t.index.build.inventory()
    groups = list(t.prior.groups(rows))
    require(seal(groups) == pin["partition"], "Evaluation partition")
    _, cost = t.prior.index(rows)
    require(
        pred["index"] == cost
        and all(
            c["analyze"] == 90 and c["parity"] == 18 for c in cost["costs"].values()
        ),
        "Build summary",
    )
    cells = defaultdict(lambda: defaultdict(list))
    timings = defaultdict(list)
    supported = Counter()
    for app, block, view, x, y in groups:
        packet = pred["outputs"].pop(f"{app}/{block}/{view}")
        require(
            set(packet["controls"]) == set(t.CONTROLS)
            and set(packet["arms"]) == set(pin["arms"]),
            "Missing methods",
        )
        require(
            len(x) == len(y) == 80 and len(set(x) & set(y)) == pin["views"][view],
            "Wrong overlap",
        )
        timings["controls_combined"].append(packet["control_seconds"])
        links = packet["controls"].copy()
        for name, result in packet["arms"].items():
            links[name] = result["links"]
            if result["anchors"]:
                independent.outcome(x, y, result["anchors"])
                require(
                    len(result["anchors"]) >= 8
                    and pin["arms"][name]["params"]["weight"] > 0,
                    "Unsupported context",
                )
                supported[name] += 1
            timings[name].append(result["seconds"])
        for name, values in recount(x, y, links).items():
            for source in (app, "all"):
                cells[f"{source}/{view}"][name].extend(values)
    require(not pred["outputs"] and len(cells) == 16, "Unaccounted groups")
    scores = {key: assess(entries) for key, entries in cells.items()}
    failures = {}
    for app in t.index.APPS:
        for view in ("complete", "partial"):
            key = f"{app}/{view}"
            failures[key] = issues(scores[key])
        key = f"{app}/disjoint"
        failures[key] = (
            ["false_links"] if scores[key]["methods"][t.PRIMARY]["accepted"] else []
        )
    require(
        all(len(s) == 24 and 0 < min(s) <= max(s) <= 10 for s in timings.values()),
        "Timing",
    )
    return {
        "plan": digest(t.PLAN),
        "receipt": digest(t.SEAL),
        "index": cost,
        "supported_blocks": dict(supported),
        "matching_ms": {
            k: {
                "p50": median(v) * 1000,
                "p95": sorted(v)[22] * 1000,
                "total": sum(v) * 1000,
            }
            for k, v in timings.items()
        },
        "primary": t.PRIMARY,
        "cells": scores,
        "issues": failures,
        "passed": not any(failures.values()),
        "promotion": False,
        "scope": "24 panels of 80, two disjoint blocks per origin reused across four views. References are package translations. Diagnostic consumer decisions over installed MCP embeddings. Matching costs omit vector retrieval and preparation. Timings for the seven old controls cover proposal rules together, excluding raw matrix construction. No independent proof of semantic equivalence.",
    }


if __name__ == "__main__":
    with t.index.study():
        print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
