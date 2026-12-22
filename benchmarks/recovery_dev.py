"""Calibrate residual links on three previously scored, sealed passage indexes."""

import json
from collections import Counter
from contextlib import nullcontext

import centering_dev as old
import centering_vectors as cv
import reciprocal_repeat as repeat
import reciprocal_trial as prior
from check import HERE, digest, require, verify

from examples.centered_pairs import cosine, decide, evidence


def load(receipts):
    for ctx in (nullcontext, repeat.study, cv.study):
        with ctx():
            receipts[prior.build.PLAN.name] = [
                digest(prior.build.PLAN),
                digest(prior.build.WORK / "seal"),
            ]
            _, rows = prior.build.inventory()
            values, _ = prior.index(rows)
            for name, block, view, x, y in prior.groups(rows):
                if view not in ("complete", "partial"):
                    continue
                space = old.space(values, name, x, y)
                arr = []
                for model in prior.MODELS:
                    scores = cosine(*space[model], centered=True)
                    e = evidence(scores, power=1)
                    good = decide(e, floor=0.05, bonus=1.5, threshold=1.05)
                    arr.append(
                        {p: float(e[p][0]) for p in good} if len(good) >= 48 else {}
                    )
                yield name, block, view, x, y, *arr


def calibrate():
    verify()
    receipts = {}
    data = list(load(receipts))
    require(
        len(data) == 54 and list(prior.MODELS) == ["e5-small", "paraphrase-minilm"],
        "Development population",
    )
    grid = {}
    for threshold in range(5, 51, 5):
        totals = Counter()
        for _, _, view, x, y, base, peer in data:
            used = {i for i, j in base}
            taken = {j for i, j in base}
            for (i, j), gap in peer.items():
                if base and i not in used and j not in taken and gap >= threshold / 100:
                    totals[view + ("_correct" if x[i] == y[j] else "_wrong")] += 1
        grid[str(threshold)] = {
            v: totals[v]
            for v in (
                "complete_correct",
                "complete_wrong",
                "partial_correct",
                "partial_wrong",
            )
        }
    acceptable = [
        int(k)
        for k, v in grid.items()
        if not (v["complete_wrong"] or v["partial_wrong"])
        and min(v["complete_correct"], v["partial_correct"]) > 0
    ]
    return {
        "scope": "Exploratory. Smallest tested separation adding correct links in both views without new errors. Prior manual exploration included an incorrect occupied-row lookup, discarded and recalculated here from both endpoints. No changes to E5 links.",
        "programs": {
            k: digest(HERE / k)
            for k in (
                "recovery_dev.py",
                "centering_dev.py",
                "centering_vectors.py",
                "reciprocal_vectors.py",
                "reciprocal_repeat.py",
                "reciprocal_trial.py",
                "../examples/centered_pairs.py",
            )
        },
        "archives": receipts,
        "grid_percent": grid,
        "minimum": min(acceptable) / 100,
    }


if __name__ == "__main__":
    print(json.dumps(calibrate(), indent=2, sort_keys=True))
