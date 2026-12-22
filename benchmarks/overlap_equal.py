"""Post-hoc equal-volume attribution for the original pool of suggestions."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import overlap_gate_trial as trial
from check import digest, require
from squad_context import read

from examples.pair_review_queue import queues


def score():
    data = read(trial.PRED)
    reference = read(trial.REPORT)
    spec = read(trial.PLAN)
    require(
        spec == trial.pin()
        and reference["plan"] == digest(trial.PLAN)
        and reference["seal"] == digest(trial.SEAL)
        and read(trial.SEAL)["output"] == digest(trial.PRED),
        "Bindings",
    )
    _, rows = trial.build.build.inventory()
    values, _ = trial.prior.index(rows)
    original = spec["reference"]["fixed-local"]
    buckets = defaultdict(lambda: defaultdict(Counter))
    loc = {a: k for k, apps in trial.build.SOURCES.items() for a in apps}
    for app, block, view, x, y in trial.dev.panels(rows):
        panel = data["panels"][f"{app}/{block}/{view}"]["methods"]
        spaces = trial.centering_dev.space(values, app, x, y)
        rankings = queues([spaces[m] for m in original["models"]], **original["params"])
        pool = set(map(tuple, panel["fixed-local"]["links"]))
        gate = set(map(tuple, panel[trial.PRIMARY]["links"]))
        require(
            gate <= pool and all(set(r) == pool for r in rankings.values()),
            "Candidate change",
        )
        truth = {(i, j) for i, a in enumerate(x) for j, b in enumerate(y) if a == b}
        n = len(gate)
        choices = {k: set(r[len(pool) - n :]) for k, r in rankings.items()}
        choices["stress"] = gate
        for name, kept in choices.items():
            require(len(kept) == n, "Volume")
            counts = Counter(
                panels=1,
                nonempty=int(n > 0),
                original=len(pool),
                accepted=n,
                original_wrong=len(pool - truth),
                wrong=len(kept - truth),
                introduced=len((gate - kept) - truth),
                avoided=len((kept - gate) - truth),
                changed=len(gate - kept),
                correct=len(kept & truth),
            )
            for group in ("all", loc[app], app):
                for part in (view, "pooled"):
                    buckets[f"{group}/{part}"][name].update(counts)
    for k, c in buckets.items():
        anchor = c["stress"]
        if k in reference["cells"]:
            methods = reference["cells"][k]["methods"]
            for field in ("accepted", "wrong", "correct"):
                require(anchor[field] == methods[trial.PRIMARY][field], "Changed gate")
            require(
                anchor["original_wrong"] == methods["fixed-local"]["wrong"],
                "Wrong baseline",
            )
        for counts in c.values():
            require(
                counts["accepted"] == anchor["accepted"]
                and counts["wrong"] + counts["correct"] == counts["accepted"]
                and counts["wrong"] - anchor["wrong"]
                == counts["avoided"] - counts["introduced"],
                "Paired difference",
            )
    return {
        "scope": "Diagnostic after seeing the results. Reuse earlier fixed-local suggestions. Retain the same number per panel as stress-team, ranked by the original mixture, E5, MiniLM, weaker allocation or smallest disagreement. The quota uses the team output, not ground truth. These are rankings of shared suggestions, not independent retrieval runs.",
        "report": digest(trial.REPORT),
        "adapter": digest(Path(__file__)),
        "ranking": digest(trial.HERE.parent / "examples/pair_review_queue.py"),
        "promotion": False,
        "cells": buckets,
    }


if __name__ == "__main__":
    with trial.build.study():
        print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
