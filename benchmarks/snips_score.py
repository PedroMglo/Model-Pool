"""Audit the sealed Snips proposals before computing any label-based scores."""

import json
from collections import Counter

import paired
import snips_trial as t
from check import digest, require
from squad_context import read

from examples.example_vote import ExampleVote
from examples.semantic_index import combine

CONTROLS = ("bm25", "e5", "mini")


def outcome(label, choice):
    if choice is None:
        return "outside" if label == t.ABSENT else "miss"
    if label == t.ABSENT:
        return "unsupported"
    return "correct" if choice == label else "wrong"


def loss(status, price=10):
    if status in ("unsupported", "wrong"):
        return price
    return int(status == "miss")


def quality(statuses):
    c = Counter(statuses)
    n = len(statuses)
    correct = c["correct"]
    errors = c["wrong"] + c["unsupported"]
    accepted = correct + errors
    cost = {str(w): sum(loss(s, w) for s in statuses) for w in (1, 10, 50)}
    baseline = n - c["outside"] - c["unsupported"]
    return {
        "n": n,
        "correct": correct,
        "wrong": c["wrong"],
        "false_outside": c["unsupported"],
        "withheld_supported": c["miss"],
        "withheld_outside": c["outside"],
        "accepted": accepted,
        "errors": errors,
        "loss": cost,
        "coverage": accepted / n,
        "precision": correct / accepted if accepted else None,
        "passes": accepted > 0
        and 100 * correct >= 98 * accepted
        and 10 * accepted >= 3 * n
        and cost["10"] < baseline,
    }


def view(labels, choices):
    outcomes = {
        k: [outcome(y, p) for y, p in zip(labels, v, strict=True)]
        for k, v in choices.items()
    }
    q = {k: quality(v) for k, v in outcomes.items()}
    contrasts = {}
    for candidate, controls in (("pair", CONTROLS), ("adaptive", ["pair"])):
        for base in controls:
            rows = list(zip(labels, outcomes[base], outcomes[candidate], strict=True))
            change = Counter((a, b) for _, a, b in rows)
            contrasts[candidate + "-" + base] = {
                "savings": paired.paired((y, -loss(a), -loss(b)) for y, a, b in rows),
                "recovered": sum(a != "correct" and b == "correct" for _, a, b in rows),
                "lost": sum(a == "correct" and b != "correct" for _, a, b in rows),
                "introduced": sum(loss(a) < 10 and loss(b) == 10 for _, a, b in rows),
                "shared_errors": sum(loss(a) == loss(b) == 10 for _, a, b in rows),
                "transitions": {a + "-" + b: n for (a, b), n in sorted(change.items())},
            }
    both = q["pair"]["passes"] and any(q[k]["passes"] for k in ("e5", "mini"))
    intervals = [contrasts["pair-" + k]["savings"]["interval"] for k in CONTROLS]
    return {
        "cases": len(labels),
        "by_intent": dict(sorted(Counter(labels).items())),
        "quality": q,
        "paired": contrasts,
        "primary": both and all(i is not None and i[0] > 0 for i in intervals),
        "adaptive_quality": q["adaptive"]["passes"]
        and q["adaptive"]["loss"]["10"] <= q["pair"]["loss"]["10"]
        and q["adaptive"]["errors"] <= q["pair"]["errors"],
    }


def audit(arm, docs, voter, queries, seals):
    folder = t.ROOT / arm
    require(digest(folder / "receipt") == seals[arm], "Receipt")
    pin = read(folder / "receipt")
    require(
        pin["plan"] == digest(t.PLAN)
        and 0 < pin["seconds"] <= t.SECONDS
        and pin["proposals"] == digest(folder / "proposals"),
        "Inputs",
    )
    saved = read(folder / "proposals")
    lexical, pending, parts = t.prepare(arm, docs, voter, queries)
    dense = {}
    costs = {
        "wall_seconds": pin["seconds"],
        "encoded_queries": len(pending),
        "query_batches": 0,
    }
    if pending:
        require(digest(folder / "seal") == pin["build"], "Build")
        dense, stats = t.rankings(arm, parts)
        costs["embedding"] = stats
        costs["query_batches"] = stats["by_model"][t.ARMS[arm]]["query"]["loads"]
        require(costs["query_batches"] == (len(pending) + 15) // 16, "Batches")
    else:
        require(pin["build"] is None, "Unnecessary model")
    fused = saved["fused"]
    expected = set(map(str, pending)) if arm in ("pair", "adaptive") else set()
    require(set(fused) == expected, "Fusions")
    for key, item in fused.items():
        i = int(key)
        require(
            0 < item["seconds"] <= 60
            and len(item["trace"]) == 64
            and item["rank"]
            == combine({"bm25": lexical[i], "e5": dense[i]}, size=len(docs), limit=8),
            "Ranking",
        )
    proposals = t.decide(voter, arm, lexical, dense, fused, len(queries))
    require(saved["votes"] == proposals, "Replayed choices")
    costs["fusion_queries"] = len(fused)
    costs["fusion_seconds"] = sum(x["seconds"] for x in fused.values())
    costs["reasons"] = dict(Counter(reason for _, reason in proposals))
    return [v for v, _ in proposals], costs


def report():
    require(t.plan() == read(t.PLAN), "Plan")
    stamp = t.ROOT / "sealed"
    seals = read(stamp)
    require(set(seals) == set(t.ARMS), "Arms")
    docs, support, queries, labels = t.data()
    voter = ExampleVote(docs, support)
    choices, costs = {}, {}
    for arm in t.ARMS:
        choices[arm], costs[arm] = audit(arm, docs, voter, queries, seals)
    keys = set(voter.keys)
    disjoint = [
        i for i, q in enumerate(queries) if " ".join(q.casefold().split()) not in keys
    ]
    views = {
        "all": view(labels, choices),
        "disjoint": view(
            [labels[i] for i in disjoint],
            {k: [v[i] for i in disjoint] for k, v in choices.items()},
        ),
    }
    fewer = all(
        costs["adaptive"][k] < costs["pair"][k]
        for k in ("query_batches", "encoded_queries")
    )
    for name, cost in costs.items():
        n = views["all"]["quality"][name]["correct"]
        cost["wall_ms_per_correct"] = 1000 * cost["wall_seconds"] / n if n else None
    require(read(stamp) == seals and t.plan() == read(t.PLAN), "Drift")
    return {
        "plan": digest(t.PLAN),
        "seal": digest(stamp),
        "promotion": False,
        "views": views,
        "costs": costs,
        "primary": all(v["primary"] for v in views.values()),
        "secondary": fewer and all(v["adaptive_quality"] for v in views.values()),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
