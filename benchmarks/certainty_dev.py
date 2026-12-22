"""Evaluate absolute and neighborhood floors on archived alignment scores only."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import abstention_study as old
import distractors_trial as distractors
from check import LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.search import _centered


def partial(record):
    y = record["answers"]
    require(set(y) == set(range(len(y))), "Complete pairs")
    (_, _, left, right), _ = distractors.groups(range(len(y)))
    return {
        "answers": [right.index(i) if i in right else None for i in left],
        "matrices": {
            k: [[matrix[i][y[j]] for j in right] for i in left]
            for k, matrix in record["matrices"].items()
        },
    }


def features(data, policy):
    y = data["answers"]
    matrices = data["matrices"]
    try:
        pairs, _, _ = old.dev.paired(matrices, policy)
    except PoolError as exc:
        if exc.code != "insufficient_alignment_support":
            raise
        pairs = {}
    a, b = (matrices[k] for k, _ in policy["encoders"])
    ca, cb = _centered(a), _centered(b)

    def margin(m, i, j):
        return m[i][j] - max(
            max(v for k, v in enumerate(m[i]) if j != k),
            max(row[j] for k, row in enumerate(m) if k != i),
        )

    edges = []
    for i, j in pairs:
        edges.append(
            (
                i,
                j,
                {
                    "primary": a[i][j],
                    "secondary": b[i][j],
                    "mean": (a[i][j] + b[i][j]) / 2,
                    "primary_local": ca[i][j],
                    "secondary_local": cb[i][j],
                    "both_local": min(ca[i][j], cb[i][j]),
                    "primary_margin": margin(a, i, j),
                    "secondary_margin": margin(b, i, j),
                    "both_margin": min(margin(a, i, j), margin(b, i, j)),
                    "sum_margin": margin(a, i, j) + margin(b, i, j),
                },
            )
        )
    return y, edges


def grid():
    yield "baseline", 0
    for name, start, stop, step in (
        ("primary", 75, 96, 1),
        ("secondary", 40, 91, 2),
        ("mean", 60, 91, 1),
        ("primary_local", 1, 9, 1),
        ("secondary_local", 1, 17, 1),
        ("both_local", 1, 9, 1),
        ("primary_margin", 0, 6, 1),
        ("secondary_margin", 0, 10, 1),
        ("both_margin", 0, 6, 1),
        ("sum_margin", 0, 14, 1),
    ):
        for q in range(start, stop, step):
            yield name, q / 100

    # Let strong evidence in one space rescue a weak local contrast in the other.
    for feature in ["primary_local", "primary_margin"]:
        for q in range(1, 7):
            for r in range(2, 17, 2):
                yield feature + "_or_secondary_local", [q / 100, r / 100]


def retain(f, name, floor):
    if name.endswith("_or_secondary_local"):
        return (
            f[name.removesuffix("_or_secondary_local")] >= floor[0]
            or f["secondary_local"] >= floor[1]
        )
    return name == "baseline" or f[name] >= floor


def measure(cases, name, floor):
    groups = defaultdict(Counter)
    for key, y, edges in cases:
        available = sum(v is not None for v in y)
        links = [(i, j) for i, j, f in edges if retain(f, name, floor)]
        wrong = sum(y[i] != j for i, j in links)
        omitted = available - sum(y[i] is not None for i, j in links)
        groups[key].update(
            eligible=len(y),
            available=available,
            accepted=len(links),
            wrong=wrong,
            loss=10 * wrong + omitted,
        )
    totals = Counter()
    for r in groups.values():
        totals.update(r)
    fails = sum(
        (not r["accepted"] or 50 * r["wrong"] > r["accepted"])
        if r["available"]
        else r["accepted"] != 0
        for r in groups.values()
    )
    return {"feature": name, "floor": floor, **totals, "failures": fails}, dict(groups)


def report():
    verify()
    network()
    receipts = {}
    cases = []
    policy = selection(10, "overlap")
    for title, tag, app, record in old.cases(receipts):
        views = [(tag, record)]
        if tag == "complete":
            views.extend(("disjoint", old.subset(record, i)) for i in range(2))
            if title != "distractors":
                views.append(("partial", partial(record)))
        for view, data in views:
            cases.append((f"{title}/{app}/{view}", *features(data, policy)))
    scores = [measure(cases, *args) for args in grid()]
    chosen = min(
        scores,
        key=lambda item: (item[0]["failures"], item[0]["loss"], item[0]["wrong"]),
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "receipts": receipts,
        "policy": policy,
        "method": "Archived scores only. Group by application and view. Add equal-size substitution on complete blocks and both disjoint splits. Minimize count of groups below 98% precision or without decisions when available or accepting disjoint pairs, then pooled loss, then errors, then grid order. Repeated views are dependent. Development only.",
        "grid": [r for r, g in scores],
        "baseline": scores[0][1],
        "chosen": chosen[0],
        "groups": chosen[1],
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
