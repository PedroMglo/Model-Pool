"""Calibrate partial capacity assignment on twelve earlier application indexes only."""

import json
from collections import defaultdict

import anchor_dev as dev
import anchor_trial as previous
import numpy as np
from check import HERE, digest, require, verify
from disconnected_trial import network
from squad_context import read

from examples import balanced_pairs as match
from model_pool_mcp.qualification import seal

OUTPUT = HERE / "results/balance-dev.json"
NULLS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
TEMPS = (0.025, 0.04, 0.06, 0.09)
SUPPORT = (0, 0.1, 0.2, 0.3, 0.4, 0.5)
THRESHOLDS = (
    0.51,
    0.55,
    0.6,
    0.65,
    0.7,
    0.75,
    0.8,
    0.85,
    0.9,
    0.925,
    0.95,
    0.975,
    0.99,
)
WEIGHTS = {"e5": [1], "mini": [1], "team": [0.5, 0.75, 0.25]}


def archives():
    yield from dev.training()
    with previous.index.study():
        result = read(previous.RESULT)
        require(
            result["plan"] == digest(previous.PLAN)
            and read(previous.PLAN)["vectors"]
            == digest(previous.index.build.WORK / "seal"),
            "Last trial",
        )
        _, rows = previous.index.build.inventory()
        values, meta = dev.prior.index(rows)
        require(result["index"] == meta, "Previous inventory")
        for app, _, view, left, right in dev.prior.groups(rows):
            truth = [right.index(k) if k in right else None for k in left]
            yield (app, view), truth, dev.old.space(values, app, left, right)


def fit(data, models, first, balanced):
    matrices = []
    for key, truth, space in data:
        s = match.similarity([space[m] for m in models], first_weight=first)
        matrices.append((key, np.array([-1 if v is None else v for v in truth]), s))
    grid = []
    for null in NULLS:
        for temp in TEMPS:
            counts = defaultdict(list)
            for key, truth, s in matrices:
                mass = match.allocate(s, null=null, temperature=temp, balanced=balanced)
                winner = mass.argmax(axis=1)
                best = mass.max(axis=1)
                strong = best[None, :] >= np.array(THRESHOLDS)[:, None]
                totals = strong.sum(axis=1)
                gates = totals[None, :] >= np.ceil(np.array(SUPPORT)[:, None] * len(s))
                counts[key].append(
                    np.stack(
                        [
                            gates * totals,
                            gates * (strong @ (truth != winner).astype(int)),
                            gates * (strong @ (truth != -1).astype(int)),
                        ],
                        axis=2,
                    )
                )
            shape = (len(SUPPORT), len(THRESHOLDS))
            summary = np.zeros((*shape, 5), dtype=int)
            for (_, view), panels in counts.items():
                n, wrong, assigned = np.moveaxis(np.sum(panels, axis=0), -1, 0)
                available = dev.prior.VIEWS[view] * len(panels)
                loss = 10 * wrong + available - assigned
                if view in ("complete", "partial"):
                    summary[:, :, 0] += (
                        (n < 40 * len(panels))
                        | (50 * wrong > n)
                        | (loss > 40 * len(panels))
                    )
                    summary[:, :, 1] += loss
                    summary[:, :, 2] += wrong
                    summary[:, :, 4] += n
                else:
                    summary[:, :, 0] += (
                        (n > 0) if view == "disjoint" else (50 * wrong > n)
                    )
                    summary[:, :, 3] += loss
            for i, support in enumerate(SUPPORT):
                for j, threshold in enumerate(THRESHOLDS):
                    bad, loss, wrong, stress, n = summary[i, j].tolist()
                    grid.append(
                        {
                            "failures": bad,
                            "loss": loss,
                            "wrong": wrong,
                            "stress": stress,
                            "accepted": n,
                            "params": {
                                "temperature": temp,
                                "null": null,
                                "balanced": balanced,
                                "first_weight": first,
                                "support": support,
                                "threshold": threshold,
                            },
                        }
                    )
    return grid


def order(row):
    return row["failures"], row["loss"], row["wrong"], row["stress"], -row["accepted"]


def report():
    verify()
    network()
    data = list(archives())
    sources = sorted({key[0] for key, _, _ in data})
    require(len(sources) == 12 and len(data) == 132, "Historical trials")
    choices = {}
    for mode in ("local", "balanced"):
        for label, models in dev.GROUPS.items():
            grids = [fit(data, models, w, mode == "balanced") for w in WEIGHTS[label]]
            grid = [r for g in grids for r in g]
            choices[f"{mode}-{label}"] = {
                "models": models,
                "size": len(grid),
                "grid": seal(grid),
                "choice": min(grid, key=order),
                "by_weight": [min(g, key=order) for g in grids],
            }
    return {
        "sources": sources,
        "panels": len(data),
        "numpy": np.__version__,
        "choices": choices,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "balance_dev.py",
                "anchor_dev.py",
                "centering_dev.py",
                "reciprocal_trial.py",
                "../examples/balanced_pairs.py",
                "../examples/centered_pairs.py",
                "results/recovery-dev.json",
                "results/anchor-pairs.json",
                "anchor-plan.json",
            )
        },
        "rule": "Pick fewest failed application/views, then lowest dense loss, fewest dense errors, lowest stress loss, most dense proposals. Stable grid order. Require 98% precision if accepted in any view, no disjoint links and at least 50% coverage with loss at most 0.5 per source when 80% or 100% overlap. No parameter tuning on new data.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2, allow_nan=False))
