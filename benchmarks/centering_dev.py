"""Calibrate centered reciprocal matching only on the two preceding trials."""

import json
from collections import defaultdict

import numpy as np
import reciprocal_repeat as repeat
import reciprocal_trial as prior
from check import HERE, LOCK, digest, require
from squad_context import read

from examples import centered_pairs as pairs
from model_pool_mcp.qualification import seal

A, B = prior.MODELS
WEIGHTS = {
    "e5": [{A: 100}],
    "mini": [{B: 100}],
    "team": [{A: i, B: 100 - i} for i in (25, 50, 75)],
}
BONUSES = [0, 0.5, 1, 1.5, 2]
FLOORS = [0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5]
POWERS = [0, 0.5, 1]
DEV = HERE / "results/centering-dev.json"


def space(values, name, left, right):
    return {
        model: tuple(
            [values[name, side, model, key] for key in column]
            for side, column in enumerate((left, right))
        )
        for model in prior.MODELS
    }


def archived(path):
    report = read(path)
    require(
        prior.plan() == read(prior.PLAN) and report["plan"] == digest(prior.PLAN),
        "Study changed",
    )
    _, rows = prior.build.inventory()
    values, meta = prior.index(rows)
    require(meta == report["index"], "Cost drift")
    for name, _, view, left, right in prior.groups(rows):
        yield (
            (name, view),
            [right.index(x) if x in right else None for x in left],
            space(values, name, left, right),
        )


def prepare(data, centered):
    return [
        (
            key,
            answers,
            {k: pairs.cosine(*v, centered=centered) for k, v in inputs.items()},
        )
        for key, answers, inputs in data
    ]


def summarize(data, weights, power):
    grouped = defaultdict(list)
    for k, y, matrices in data:
        combined = sum(
            matrices[name] * weight / 100 for name, weight in weights.items()
        ).clip(-1, 1)
        links = pairs.evidence(combined, power=power)
        grouped[k].extend(
            (s, t, int(y[i] != j), int(y[i] is not None))
            for (i, j), (s, t) in links.items()
        )
    return grouped


def grid(data, centered, weights, power):
    grouped = summarize(data, weights, power)
    params = [
        (floor, bonus, n / 40)
        for floor in FLOORS
        for bonus in BONUSES
        for n in range(round(40 * floor), round(40 * (1 + bonus)) + 1)
    ]
    f, b, t = np.array(params).T
    failures = np.zeros(len(params), dtype=int)
    loss = failures.copy()
    errors = failures.copy()
    accepted = failures.copy()
    for (_, view), rows in grouped.items():
        available = 3 * prior.VIEWS[view]
        features = np.array(rows).reshape(-1, 4)
        own, peers, wrong, present = features.T
        selected = (own >= f[:, None]) & (own + b[:, None] * peers >= t[:, None])
        count = selected.sum(axis=1)
        mistakes = selected @ wrong.astype(int)
        skipped = available - selected @ present.astype(int)
        failures += (
            ((count == 0) | (50 * mistakes > count)) if available else (count > 0)
        )
        loss += 10 * mistakes + skipped
        errors += mistakes
        accepted += count
    for i, (floor, bonus, threshold) in enumerate(params):
        yield {
            "params": {
                "weights": weights,
                "centered": centered,
                "power": power,
                "floor": floor,
                "bonus": bonus,
                "threshold": threshold,
            },
            "failures": int(failures[i]),
            "loss": int(loss[i]),
            "errors": int(errors[i]),
            "accepted": int(accepted[i]),
        }


def key(r):
    return r["failures"], r["loss"], r["errors"]


def report():
    data = list(archived(repeat.FIRST_REPORT))
    second = HERE / "results/reciprocal-repeat.json"
    with repeat.study():
        data.extend(archived(second))
    require(len(data) == 72 and len({k[0] for k, _, _ in data}) == 6, "Population")
    winners = {}
    for centered in (False, True):
        prepared = prepare(data, centered)
        for label, weights in WEIGHTS.items():
            records = [
                r
                for w in weights
                for p in POWERS
                for r in grid(prepared, centered, w, p)
            ]
            for adaptive in (False, True):
                group = [r for r in records if adaptive or not r["params"]["bonus"]]
                best = min(group, key=key)
                name = (
                    label
                    + ("-center" if centered else "-raw")
                    + ("-adaptive" if adaptive else "-fixed")
                )
                winners[name] = {"size": len(group), "grid": seal(group), "best": best}
    return {
        "protocol": LOCK,
        "pins": {
            str(p.relative_to(HERE.parent)): digest(p)
            for p in (
                HERE / "centering_dev.py",
                HERE.parent / "examples/centered_pairs.py",
                HERE / "reciprocal_trial.py",
                HERE / "reciprocal_vectors.py",
                HERE / "reciprocal_repeat.py",
                repeat.FIRST_REPORT,
                second,
            )
        },
        "numpy": np.__version__,
        "winners": winners,
        "scope": "Post hoc six known applications and four dependent views. Minimize app-view failures at 98% precision with at least one proposal when pairs exist and none on disjoint lists. Then minimize loss at price ten, then errors and grid order. The adaptive search includes zero bonus. No refit on the new applications. No model weight changes.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
