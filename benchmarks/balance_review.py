"""Post-hoc prioritization of human review at identical per-panel volumes."""

import json
from collections import Counter, defaultdict

import balance_transfer as repeat
import balance_trial as trial
from check import HERE, digest, require
from disconnected_trial import network
from squad_context import read

from examples.pair_review_queue import queues

BUDGETS = (5, 10, 20, 50)


def review(orders, errors):
    cells = {}
    items = orders["proposal"]
    require(
        len(set(items)) == len(items) and set(errors) <= set(items), "Unknown errors"
    )
    for label, seq in orders.items():
        require(len(seq) == len(items) and set(seq) == set(items), "Unequal work")
        for pct in BUDGETS:
            n = (pct * len(seq) + 99) // 100
            caught = len(set(seq[:n]) & errors)
            cells[f"{label}/{pct}"] = Counter(
                accepted=len(seq),
                review=n,
                errors=len(errors),
                caught=caught,
                correct_held=n - caught,
                residual=len(errors) - caught,
            )
    return cells


def audit(report):
    result = read(report)
    pin = read(trial.PLAN)
    pred = read(trial.PRED)
    require(
        result["plan"] == digest(trial.PLAN)
        and result["receipt"] == digest(trial.SEAL)
        and read(trial.SEAL)["output"] == digest(trial.PRED),
        "Changed links",
    )
    settings = pin["arms"][trial.PRIMARY]
    _, rows = trial.index.build.inventory()
    values, _ = trial.prior.index(rows)
    out = defaultdict(lambda: defaultdict(Counter))
    overlap = defaultdict(Counter)
    for app, block, view, x, y in trial.prior.groups(rows):
        space = trial.calibration.old.space(values, app, x, y)
        rankings = queues([space[m] for m in settings["models"]], **settings["params"])
        packet = pred["outputs"][f"{app}/{block}/{view}"]["arms"][trial.PRIMARY]
        links = set(map(tuple, packet["links"]))
        require(links == set(rankings["proposal"]), "Changed proposals")
        errors = {(i, j) for i, j in links if x[i] != y[j]}
        scores = review(rankings, errors)
        for group in (app, "all"):
            key = f"{group}/{view}"
            for cell, counts in scores.items():
                out[key][cell].update(counts)
            # What did the second model actually add to the first reviewer's queue?
            n = (len(links) + 9) // 10
            a, b = (errors.intersection(rankings[k][:n]) for k in ("first", "second"))
            overlap[key].update(
                both=len(a & b),
                first_only=len(a - b),
                second_only=len(b - a),
                neither=len(errors - a - b),
            )
    for k, data in out.items():
        row = result["cells"][k]["methods"][trial.PRIMARY]
        require(
            all(
                v["errors"] == row["wrong"] and v["accepted"] == row["accepted"]
                for v in data.values()
            ),
            "Reference mismatch",
        )
    return {"report": digest(report), "cells": out, "overlap_at_ten": overlap}


def summary():
    network()
    with trial.index.study():
        a = audit(trial.REPORT)
    with repeat.study():
        b = audit(repeat.REPORT)
    return {
        "initial": a,
        "repeat": b,
        "adapter": digest(HERE / "balance_review.py"),
        "consumer": digest(HERE.parent / "examples/pair_review_queue.py"),
        "promotion": False,
        "scope": "Diagnostic after seeing errors. Hold out ceil(percentage times proposed links) per panel for review. Compare identical proposals, no human oracle, no new model calls. First and second are review scores from each single encoder at the team's fixed parameters. They do not generate these links independently. No claim about performance on unseen data.",
    }


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2, sort_keys=True, allow_nan=False))
