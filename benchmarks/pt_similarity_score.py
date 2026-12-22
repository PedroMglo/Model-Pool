"""Evaluate the frozen supplementary PT-PT comparison after both arms are sealed."""

import json
import math
import random
from collections import defaultdict
from itertools import combinations
from statistics import correlation, fmean

from check import digest, require
from pt_similarity import DATA, MODELS, PINS, components, jaccard, pin, rows


def ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(order)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[i]] == values[order[j]]:
            j += 1
        for k in order[i:j]:
            result[k] = (i + j) / (2 * len(order))
        i = j
    return result


def combine(scores):
    ranked = {m: ranks(v) for m, v in scores.items()}
    joined = {}
    for n in range(2, len(scores) + 1):
        for names in combinations(scores, n):
            joined["+".join(names)] = [
                fmean(d) for d in zip(*(ranked[m] for m in names), strict=True)
            ]
    return {**scores, **joined}


def pearson(a, b):
    if min(a) == max(a) or min(b) == max(b):
        return None
    return correlation(a, b)


def interval(v):
    if len(v) != 2000 or any(x is None for x in v):
        return None
    ordered = sorted(v)
    return [ordered[49], ordered[1949]]


def metrics(truth, groups, scores):
    clusters = defaultdict(list)
    for i, unit in enumerate(groups):
        clusters[unit].append(i)
    rng = random.Random(20261218)
    units = sorted(clusters)
    stats = {
        m: {"pearson": pearson(truth, v), "spearman": pearson(ranks(truth), ranks(v))}
        for m, v in scores.items()
    }
    draws = defaultdict(list)
    if len(units) > 1:
        for _ in range(2000):
            ids = [i for k in rng.choices(units, k=len(units)) for i in clusters[k]]
            y = [truth[i] for i in ids]
            for m, v in scores.items():
                draws[m].append(pearson(y, [v[i] for i in ids]))
    for m, item in stats.items():
        item["pearson_interval"] = interval(draws[m])
    deltas = {}
    for method in scores:
        members = method.split("+")
        if len(members) < 2:
            continue
        deltas[method] = {}
        for member in members:
            base = "+".join(m for m in members if m != member)
            a, b = stats[method]["pearson"], stats[base]["pearson"]
            samples = [
                None if x is None or y is None else x - y
                for x, y in zip(draws[method], draws[base], strict=True)
            ]
            deltas[method][member] = {
                "over": base,
                "delta": None if a is None or b is None else a - b,
                "interval": interval(samples),
            }
    return {
        "pairs": len(truth),
        "groups": len(units),
        "methods": stats,
        "marginal_pearson": deltas,
    }


def score():
    folder = DATA / "trial"
    meta = folder / "seal.json"
    seal = json.loads(meta.read_text())
    require(all(digest(folder / k) == v for k, v in seal["files"].items()), "Seal")
    require(
        set(seal["files"]) == {p.name for p in folder.iterdir() if p != meta}, "Scope"
    )
    frozen = json.loads((folder / "freeze.json").read_text())
    require(pin() == frozen, "Freeze")
    pairs = list(rows("validation"))
    training = list(rows("train"))
    require(len(pairs) == 1500 and len(training) == 5749, "Counts")
    units = components(training, pairs)
    scores = {"jaccard": [jaccard(x, y) for x, y in pairs]}
    execution = {}
    for m in MODELS:
        batches = [
            json.loads((folder / f"{m}-{i:03}.json").read_text())
            for i in range(math.ceil(len(pairs) / 8))
        ]
        reps = {b["representation"] for b in batches}
        require(len(reps) == 1 and PINS[m] in next(iter(reps)), "Identity")
        scores[m] = [v for b in batches for v in b["scores"]]
        require(
            len(scores[m]) == len(pairs) and all(abs(x) <= 1.0001 for x in scores[m]),
            "Cosines",
        )
        times = sorted(b["seconds"] for b in batches)
        audits = sum(b["audit"] for b in batches)
        execution[m] = {
            "engine": (folder / (m + ".engine")).read_text(),
            "representation": next(iter(reps)),
            "batches": len(times),
            "loads": sum(b["loads"] for b in batches),
            "seconds": sum(times),
            "cold": batches[0]["seconds"],
            "p50": times[len(times) // 2],
            "p95": times[math.ceil(0.95 * len(times)) - 1],
            "peak_kib": max(b["peak_kib"] for b in batches),
            "parity": audits,
            "traces": len(times) + 3 * audits,
        }
    variants = combine(scores)
    truth = list(rows("validation", True))
    require(len(truth) == len(pairs) and all(0 <= y <= 5 for y in truth), "Labels")
    strata = {}
    for label, idx in [
        ("validation", list(range(len(pairs)))),
        ("without_train_overlap", [i for i, (_, seen) in enumerate(units) if not seen]),
    ]:
        strata[label] = metrics(
            [truth[i] for i in idx],
            [units[i][0] for i in idx],
            {k: [v[i] for i in idx] for k, v in variants.items()},
        )
    return {
        "receipt": frozen,
        "sealed": digest(meta),
        "execution": execution,
        "seconds": seal["seconds"],
        "case_max": seal["case_max"],
        "strata": strata,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
