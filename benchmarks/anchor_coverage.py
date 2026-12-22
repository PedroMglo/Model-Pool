"""Second development criterion for overlapping lists with a coverage requirement."""

import json
from collections import defaultdict

import anchor_dev as dev
import numpy as np
from check import HERE, digest, require, verify
from disconnected_trial import network
from squad_context import read

from examples.centered_pairs import evidence
from model_pool_mcp.qualification import seal

OUTPUT = HERE / "results/anchor-coverage.json"


def fit(data, models, weight):
    samples = defaultdict(list)
    for k, y, space in data:
        if k[1] == "sparse":
            continue
        matrix, _ = dev.scores([space[m] for m in models], weight=weight)
        for (i, j), (gap, others) in evidence(matrix, power=1).items():
            samples[k].append((gap, others, int(y[i] != j), int(y[i] is not None)))
    params = [
        (floor, bonus, n / 40)
        for floor in dev.old.FLOORS
        for bonus in dev.old.BONUSES
        for n in range(round(40 * floor), round(40 * (1 + bonus)) + 1)
    ]
    f, b, t = np.array(params).T
    hits = np.zeros((len(params), 4), dtype=int)
    require(len(samples) == 27, "Incomplete grouped samples")
    for (_, view), rows in samples.items():
        own, peers, wrong, present = np.array(rows).T
        chosen = (own >= f[:, None]) & (own + b[:, None] * peers >= t[:, None])
        accepted = chosen.sum(axis=1)
        mistakes = chosen @ wrong.astype(int)
        skipped = 3 * dev.prior.VIEWS[view] - chosen @ present.astype(int)
        bad = (
            (accepted > 0)
            if view == "disjoint"
            else ((accepted < 120) | (50 * mistakes > accepted))
        )
        hits += np.stack([bad, 10 * mistakes + skipped, mistakes, accepted], axis=1)
    first = min(range(len(params)), key=lambda i: tuple(hits[i, :3]))
    return {
        "size": len(params),
        "grid": seal([params, hits.tolist()]),
        "params": dict(zip(("floor", "bonus", "threshold"), params[first]))
        | {"weight": weight},
        **dict(zip(("failures", "loss", "errors", "accepted"), hits[first].tolist())),
    }


def report():
    verify()
    network()
    earlier = read(dev.DEV)
    require(
        all(digest(HERE / k) == v for k, v in earlier["helpers"].items()),
        "Development drift",
    )
    data = list(dev.training())
    require(len(data) == 108, "History")
    choices = {}
    for name, models in dev.GROUPS.items():
        trials = [fit(data, models, w) for w in dev.WEIGHTS]
        choices[name] = {
            "grid": trials,
            "plain": trials[0]["params"],
            "context": min(trials[1:], key=dev.old.key)["params"],
        }
    return {
        "choices": choices,
        "previous": digest(dev.DEV),
        "adapter": digest(HERE / "anchor_coverage.py"),
        "scope": "Post hoc calibration on the same nine previous apps only. Earlier sparse objective retained as controls. Expect overlapping lists: require at least half the sources linked at >=98% precision per complete and partial view. No disjoint proposals. Omit sparse from training. Minimize app-view failures then total loss at ten, then mistakes, then grid order.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
