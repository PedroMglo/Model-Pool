"""Calibrate refusal and counterfactual competition on historical catalogues."""

import json
from itertools import product

import balance_transfer as repeat
import balance_trial as earlier
import centering_dev
import entailment_transfer as transfer
import numpy as np
import reciprocal_trial as previous
from check import HERE, digest, require, verify
from disconnected_trial import network

from examples.overlap_gate import alternatives
from model_pool_mcp.qualification import seal

OUT = HERE / "results/overlap-calibration.json"
VIEWS = {
    "complete": 80,
    "partial": 64,
    "medium": 48,
    "limited": 32,
    "sparse": 16,
    "disjoint": 0,
    "near": 64,
}
MODELS = {
    "e5": [previous.MODELS[0]],
    "mini": [previous.MODELS[1]],
    "team": list(previous.MODELS),
}
THRESHOLDS = (0.51, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9)
PENALTIES = (0.05, 0.10, 0.20, 0.30, 0.5, 0.75, 1.0)
SUPPORTS = (0, 0.2, 0.3, 0.35, 0.4, 0.45, 0.5)


def trigrams(text):
    s = " " + text.casefold() + " "
    return {s[i : i + 3] for i in range(len(s) - 2)}


def hard(pairs, left, spare):
    # The evaluator replaces sixteen partners with lexically similar English
    # neighbours' translations. The consumer sees neither IDs nor English decoys.
    grams = {key: trigrams(pairs[key][0]) for key in left + spare}
    ranked = sorted(
        (-len(grams[a] & grams[b]) / max(1, len(grams[a] | grams[b])), a, b)
        for a in left
        for b in spare
    )
    removed = set()
    used = set()
    for _, a, b in ranked:
        if a not in removed and b not in used:
            removed.add(a)
            used.add(b)
            if len(removed) == 16:
                break
    return [k for k in left if k not in removed] + sorted(used)


def panels(rows):
    for app, pairs in rows.items():
        keys = list(pairs)
        for block in range(previous.build.BLOCKS):
            group = keys[160 * block : 160 * (block + 1)]
            left = sorted(group[::2], key=lambda k: seal(["source", k]))
            spare = group[1::2]
            for view, n in VIEWS.items():
                target = (
                    hard(pairs, left, spare) if view == "near" else left[:n] + spare[n:]
                )
                right = sorted(target, key=lambda k: seal(["target", k]))
                require(
                    len(set(left)) == len(set(right)) == 80
                    and len(set(left) & set(right)) == n,
                    "Panel",
                )
                yield app, block, view, sorted(left), right


def training():
    for study in (earlier.index.study, repeat.study, transfer.study):
        with study():
            _, rows = previous.build.inventory()
            vectors, _ = previous.index(rows)
            for app, block, view, left, right in panels(rows):
                truth = [right.index(k) if k in right else -1 for k in left]
                yield (
                    (app, block, view),
                    truth,
                    centering_dev.space(vectors, app, left, right),
                )


def fit(data, models, share, penalties):
    grid = list(product(THRESHOLDS, penalties, SUPPORTS))
    t, p, s = (np.array(col)[:, None] for col in zip(*grid, strict=True))
    stats = np.zeros((len(grid), 6), dtype=int)
    for (_, _, view), truth, space in data:
        shape, links = alternatives([space[m] for m in models], first_weight=share)
        require(shape == (80, 80), "Dimensions")
        scores = np.array([[w, a] for _, _, w, a in links], dtype=float).reshape(-1, 2)
        chosen = scores[:, 0] - p * scores[:, 1] >= t
        n = chosen.sum(axis=1)
        chosen &= n[:, None] >= np.ceil(80 * s)
        n = chosen.sum(axis=1)
        wrong = chosen @ np.array([truth[i] != j for i, j, _, _ in links], dtype=int)
        assigned = chosen @ np.array(
            [truth[i] != -1 for i, _, _, _ in links], dtype=int
        )
        omitted = VIEWS[view] - assigned
        stats[:, 0] += 50 * wrong > n
        if VIEWS[view] >= 64:
            stats[:, 0] += n < 40
            stats[:, 2] += wrong
        stats[:, 1] += 10 * wrong + omitted
        stats[:, 3] += wrong
        stats[:, 4] += omitted
        stats[:, 5] += n
    best = min(range(len(grid)), key=lambda i: (*stats[i, :5], i))
    t, p, s = grid[best]
    return {
        "params": {"first_weight": share, "threshold": t, "penalty": p, "support": s},
        "counts": stats[best].tolist(),
        "candidates": len(grid),
        "grid": seal(stats.tolist()),
    }


def dev():
    network()
    verify()
    data = list(training())
    origins = sorted({key[0] for key, _, _ in data})
    require(len(origins) == 15 and len(data) == 126, "Historical panels")
    choices = {}
    for name, models in MODELS.items():
        for variant, penalties in (("plain", [0]), ("stress", PENALTIES)):
            rows = [
                fit(data, models, share, penalties)
                for share in ([1] if len(models) == 1 else [0.75, 0.5, 0.25])
            ]
            choices[variant + "-" + name] = {
                "models": models,
                "best": min(rows, key=lambda a: a["counts"][:5]),
                "grid": rows,
            }
    return {
        "origins": origins,
        "panels": len(data),
        "views": VIEWS,
        "choices": choices,
        "thresholds": THRESHOLDS,
        "supports": SUPPORTS,
        "penalties": PENALTIES,
        "scope": "Historical only, 18 blocks of 80, seven dependent views each. Minimize panel precision failures below 98% and coverage failures below 50% where >=64 partners exist, then loss at 10 per wrong and one per skipped available, errors in high overlap, total errors, omitted. Final column is proposals. Stable grid order for ties.",
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "overlap_dev.py",
                "../examples/overlap_gate.py",
                "../examples/balanced_pairs.py",
                "../examples/centered_pairs.py",
                "reciprocal_trial.py",
                "centering_dev.py",
                "balance_transfer.py",
                "balance_vectors.py",
                "entailment_transfer.py",
            )
        },
    }


if __name__ == "__main__":
    print(json.dumps(dev(), indent=2, sort_keys=True, allow_nan=False))
