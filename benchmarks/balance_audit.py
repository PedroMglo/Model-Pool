"""Replay both sealed campaigns, reorder both lists and verify all fixed variants."""

import json
from collections import Counter

import balance_score
import balance_transfer as repeat
import balance_trial as trial
import numpy as np
from check import HERE, digest, require, verify
from disconnected_trial import network
from squad_context import read

from model_pool_mcp.qualification import seal

REPORT = HERE / "results/balance-audit.json"


def audit(second):
    score = repeat.score.score if second else balance_score.score
    published = repeat.REPORT if second else trial.REPORT
    require(score() == read(published), "Score drift")
    design = read(trial.PLAN)
    pred = read(trial.PRED)
    _, rows = trial.index.build.inventory()
    values, _ = trial.prior.index(rows)
    checked = Counter()
    for app, block, view, x, y in trial.prior.groups(rows):
        space = trial.calibration.old.space(values, app, x, y)
        panel = pred["outputs"][f"{app}/{block}/{view}"]["arms"]
        rng = np.random.default_rng(int(seal([app, block, view])[:12], 16))
        first, other = rng.permutation(len(x)), rng.permutation(len(y))
        shuffled = {
            k: (np.asarray(a)[first], np.asarray(b)[other])
            for k, (a, b) in space.items()
        }
        for name, arm in design["arms"].items():
            proposals = trial.apply(shuffled, arm)
            restored = sorted((int(first[i]), int(other[j])) for i, j in proposals)
            require(
                restored == list(map(tuple, panel[name]["links"])),
                "Order-sensitive suggestions",
            )
            checked[name] += 1
    require(all(v == 24 for v in checked.values()), "Missing replay")
    return {
        "report": digest(published),
        "plan": digest(trial.PLAN),
        "permutations": sum(checked.values()),
        "methods": dict(checked),
    }


def development():
    """Recompute every winning grid cell with the public decision function."""
    history = read(trial.dev.OUTPUT)
    data = list(trial.dev.archives())
    rebuilt = {}
    for name, row in history["choices"].items():
        summary = Counter()
        for (app, view), truth, space in data:
            chosen = dict(
                trial.apply(
                    space, {"models": row["models"], "params": row["choice"]["params"]}
                )
            )
            wrong = sum(truth[i] != j for i, j in chosen.items())
            skipped = sum(
                k is not None and i not in chosen for i, k in enumerate(truth)
            )
            if view in ("complete", "partial"):
                summary.update(
                    loss=10 * wrong + skipped, wrong=wrong, accepted=len(chosen)
                )
            else:
                summary.update(stress=10 * wrong + skipped)
        require(
            all(row["choice"][k] == v for k, v in summary.items()), "Development loss"
        )
        rebuilt[name] = dict(summary)
    return rebuilt


def main():
    network()
    verify()
    dev = development()
    with trial.index.study():
        first = audit(False)
    with repeat.study():
        second = audit(True)
    network()
    return {
        "development": dev,
        "initial": first,
        "repeat": second,
        "audit": digest(HERE / "balance_audit.py"),
        "scope": "Real sealed MCP outputs. Recompute the six winning development rules, replay both scorers, then independently permute both lists for every new variant in every panel. This verifies order invariance, not semantic equivalence.",
    }


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, sort_keys=True, allow_nan=False))
