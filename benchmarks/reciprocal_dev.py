"""Calibrate scores for each control and the pair on archived matrices only."""

import json
from collections import Counter, defaultdict

import abstention_study as archive
import certainty_dev
from check import HERE, LOCK, digest, verify
from disconnected_trial import network

from examples import reciprocal_match as matching
from model_pool_mcp.qualification import seal

SHARES = {"e5-small": [100], "paraphrase-minilm": [0], "team": [25, 50, 75]}
TEMPERATURES = [0.01, 0.02, 0.04, 0.08]
NULLS = [-0.15, -0.05, 0, 0.05, 0.1, 0.15]
CUTOFFS = [0, 0.1, 0.25, 0.5, 0.75, 0.9]


def cases(receipts):
    for title, tag, app, record in archive.cases(receipts):
        views = [(tag, record)]
        if tag == "complete":
            views.extend(("disjoint", archive.subset(record, i)) for i in range(2))
            if title != "distractors":
                views.append(("partial", certainty_dev.partial(record)))
        for view, item in views:
            yield f"{app}/{view}", item["matrices"], item["answers"]


def counts(y, edges):
    available = sum(j is not None for j in y)
    wrong = sum(y[i] != j for i, j in edges)
    absent = sum(y[i] is None for i, _ in edges)
    skipped = available - len(edges) + absent
    return Counter(
        eligible=len(y),
        available=available,
        accepted=len(edges),
        correct=len(edges) - wrong,
        wrong=wrong,
        on_missing=absent,
        skipped=skipped,
        loss=10 * wrong + skipped,
    )


def failure(c):
    if not c["available"]:
        return c["accepted"] > 0
    return not c["accepted"] or 50 * c["wrong"] > c["accepted"]


def grid(data, shares):
    for share in shares:
        prepared = [
            (key, matching.combine(matrices, share), y) for key, matrices, y in data
        ]
        for temperature in TEMPERATURES:
            for null in NULLS:
                settings = [(c, n) for n in (1, 2, 3) for c in CUTOFFS]
                groups = [defaultdict(Counter) for _ in settings]
                for key, matrix, y in prepared:
                    links = matching.strengths(matrix, temperature, null)
                    for (cutoff, eighths), group in zip(settings, groups, strict=True):
                        edges = matching.select(
                            links, max(len(matrix), len(matrix[0])), cutoff, eighths
                        )
                        group[key].update(counts(y, edges))
                for (cutoff, eighths), group in zip(settings, groups, strict=True):
                    total = Counter()
                    for c in group.values():
                        total.update(c)
                    yield {
                        "params": {
                            "share": share,
                            "temperature": temperature,
                            "null": null,
                            "cutoff": cutoff,
                            "eighths": eighths,
                        },
                        "failed": sorted(k for k, c in group.items() if failure(c)),
                        **total,
                    }


def report():
    verify()
    network()
    receipts = {}
    data = list(cases(receipts))
    arms = {}
    for name, shares in SHARES.items():
        scores = list(grid(data, shares))
        best = min(scores, key=lambda r: (len(r["failed"]), r["loss"], r["wrong"]))
        arms[name] = {
            "choices": len(scores),
            "grid_digest": seal(scores),
            "best": best,
            "first_pass": min(
                (r for r in scores if r["params"]["eighths"] == 1),
                key=lambda r: (len(r["failed"]), r["loss"], r["wrong"]),
            ),
            "cost": min(scores, key=lambda r: (r["loss"], r["wrong"])),
        }
    return {
        "protocol": LOCK,
        "receipts": receipts,
        "programs": {
            k: digest(HERE / k)
            for k in (
                "reciprocal_dev.py",
                "../examples/reciprocal_match.py",
                "certainty_dev.py",
                "abstention_study.py",
                "distractors_trial.py",
            )
        },
        "arms": arms,
        "scope": "Development only. Reuse earlier complete, incomplete, substituted and disjoint views from nine applications. Count failures per app and view at 98% precision, require decisions with available pairs and none on disjoint. Minimize failures, loss at price ten, errors, grid order. Expanded list support from one to one, two or three eighths after the first development pass. Cost-only sensitivity ignores the qualification gate. The team searches three weights. Repeated cases are dependent.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
