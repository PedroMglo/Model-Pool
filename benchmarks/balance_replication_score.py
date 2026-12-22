"""Recheck costs and all panels for a fresh cohort using the original loss."""

from collections import defaultdict
from statistics import median

import balance_trial as trial
from anchor_score import assess
from balance_score import issues, recount
from check import digest, require
from squad_context import read

from model_pool_mcp.qualification import seal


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
            and c["parity"] == 36
            and c["texts"] == 1440
            and 0 < c["peak_kib"] <= 3500 * 1024
            for c in cost["costs"].values()
        ),
        "Build summary",
    )
    cells = {}
    totals = defaultdict(lambda: defaultdict(list))
    timings = defaultdict(list)
    failures = {}
    for app, block, view, x, y in groups:
        packet = pred["outputs"].pop(f"{app}/{block}/{view}")
        require(
            set(packet["controls"]) == set(pin["controls"])
            and set(packet["arms"]) == set(pin["arms"] | pin["baselines"]),
            "Missing arms",
        )
        require(
            block == 0
            and len(x) == len(y) == 80
            and len(set(x) & set(y)) == pin["views"][view],
            "Overlap",
        )
        timings["controls_combined"].append(packet["control_seconds"])
        links = packet["controls"].copy()
        for name, result in packet["arms"].items():
            links[name] = result["links"]
            timings[name].append(result["seconds"])
        require(len(links) == 33, "Method collision")
        values = recount(x, y, links)
        key = f"{app}/{view}"
        cells[key] = assess(values, trial.PRIMARY)
        methods = cells[key]["methods"]
        if view in ("complete", "partial"):
            failures[key] = issues(methods)
        elif view == "disjoint":
            failures[key] = (
                ["false_links"] if methods[trial.PRIMARY]["accepted"] else []
            )
        for method, actions in values.items():
            totals[view][method].extend(actions)
    require(
        not pred["outputs"]
        and len(cells) == 24
        and all(len(v) == 24 and 0 < min(v) <= max(v) <= 10 for v in timings.values()),
        "Outputs",
    )
    for view, values in totals.items():
        cells["all/" + view] = assess(values, trial.PRIMARY)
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
        "cells": cells,
        "issues": failures,
        "passed": not any(failures.values()),
        "promotion": False,
        "scope": "Six disjoint applications. One 80-source block per app. Four views per block. Diagnostic consumer on the shared MCP embeddings. Timings exclude preparation and inference. Seven historical controls timed together. No semantic certification.",
    }
