"""Calibrate contextual and plain controls on nine previous application indexes."""

import json
from contextlib import nullcontext

import centering_dev as old
import centering_vectors as cv
import numpy as np
import reciprocal_repeat as repeat
import reciprocal_trial as prior
from check import HERE, digest, require, verify
from disconnected_trial import network
from squad_context import read

from examples.anchor_pairs import scores
from model_pool_mcp.qualification import seal

DEV = HERE / "results/anchor-dev.json"
A, B = prior.MODELS
GROUPS = {"e5": [A], "mini": [B], "team": [A, B]}
WEIGHTS = (0, 0.125, 0.25, 0.5)
ARCHIVE = HERE / "results/recovery-dev.json"


def training():
    pins = read(ARCHIVE)["archives"]
    for ctx in (nullcontext, repeat.study, cv.study):
        with ctx():
            plan = prior.build.PLAN
            require(
                [digest(plan), digest(prior.build.WORK / "seal")] == pins[plan.name],
                "Known corpus",
            )
            _, rows = prior.build.inventory()
            values, _ = prior.index(rows)
            for name, _, view, left, right in prior.groups(rows):
                y = [right.index(k) if k in right else None for k in left]
                yield (name, view), y, old.space(values, name, left, right)


def calibrate(data, models, weight):
    samples = []
    supported = 0
    for key, truth, space in data:
        matrix, anchors = scores([space[k] for k in models], weight=weight)
        samples.append((key, truth, {"score": matrix}))
        supported += len(anchors) >= 8
    # Use exactly the same decision grid for all 12 sets of score matrices.
    rows = list(old.grid(samples, True, {"score": 100}, 1))
    best = min(rows, key=old.key)
    return {
        "grid": seal(rows),
        "size": len(rows),
        "supported": supported,
        "params": {
            "weight": weight,
            **{k: best["params"][k] for k in ("floor", "bonus", "threshold")},
        },
        **{k: best[k] for k in ("failures", "errors", "accepted", "loss")},
    }


def report():
    verify()
    network()
    data = list(training())
    require(
        len(data) == 108 and len({k[0] for k, _, _ in data}) == 9,
        "Previous applications",
    )
    choices = {}
    for name, models in GROUPS.items():
        results = [calibrate(data, models, w) for w in WEIGHTS]
        choices[name] = {
            "grid": results,
            "plain": results[0]["params"],
            "context": min(results[1:], key=old.key)["params"],
        }
    return {
        "archive": digest(ARCHIVE),
        "numpy": np.__version__,
        "choices": choices,
        "sources": sorted({k[0] for k, _, _ in data}),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "anchor_dev.py",
                "centering_dev.py",
                "centering_vectors.py",
                "reciprocal_trial.py",
                "reciprocal_repeat.py",
                "../examples/anchor_pairs.py",
                "../examples/centered_pairs.py",
            )
        },
        "scope": "Nine known applications, 27 blocks, four dependent views. Select within each family, plain and contextual separately. Minimize app-view failures at 98% precision with nonempty proposals where targets exist, zero on disjoint. Then minimum loss at price ten, then fewer errors, then grid order. The three nonzero profile weights are calibrated only here. No trained weights.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
