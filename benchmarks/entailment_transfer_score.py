"""Reproduce the predetermined nine review orders and compare paired errors."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import entailment_transfer as transfer
from check import digest, require
from entailment_queue import inputs, plan, review
from inference_transfer import read

from examples.bilingual_entailment import order
from model_pool_mcp.qualification import seal


def check_scores(pairs, spec, raw):
    require(
        len(pairs) == spec["unique"] == len(raw["scores"])
        and spec["pairs"] == seal(pairs),
        "Pair identities",
    )
    costs = raw["costs"]
    require(
        raw["events"] == {"worker": len(costs), "server": 1, "started": len(costs) + 1}
        and sum(c["seconds"] for c in costs) <= raw["seconds"] <= spec["max_seconds"],
        "NLI time or events",
    )
    for start, cost in zip(range(0, len(pairs), 32), costs, strict=True):
        payload = [
            {"evidence": a, "claim": b}
            for left, right in pairs[start : start + 32]
            for a, b in ((left, right), (right, left))
        ]
        expected = {
            "language": "multilingual",
            "capabilities": ["verify_claim"],
            "inputs": {"claim_pairs": payload},
            "policy": {
                "max_steps": len(payload),
                "max_threads": 1,
                "max_mib": 3072,
                "max_seconds": 90,
                "include_intermediate": True,
            },
        }
        require(
            cost["request"] == seal(expected)
            and cost["steps"] == len(payload)
            and 0 < cost["seconds"] <= 90
            and 0 < cost["kib"] <= 3072 * 1024
            and len(cost["evidence"]) == 64,
            "Mismatched batch",
        )
    return dict(zip(pairs, raw["scores"], strict=True))


def inspect_panel(rankings, values, x, y):
    queues = order(rankings, values)
    original = rankings["proposal"]
    weakest = sorted(original, key=lambda p: (min(values[p]), p))
    expected = sorted(
        original,
        key=lambda p: (original.index(p) + weakest.index(p), original.index(p)),
    )
    require(queues["fused"] == expected and len(queues) == 9, "Fusion")
    errors = {p for p in original if x[p[0]] != y[p[1]]}
    counts = review(queues, errors)
    for name, q in queues.items():
        for pct in (5, 10, 20, 50):
            n = (len(q) * pct + 99) // 100
            row = counts[f"{name}/{pct}"]
            require(
                row["review"] == n
                and row["residual"] == sum(x[i] != y[j] for i, j in q[n:]),
                "Inspection order",
            )
    return counts


def decide(buckets, primary, apps):
    verdicts = {}
    for app in [*apps, "all"]:
        for view in ("complete", "partial", "sparse", "disjoint"):
            key = f"{app}/{view}"
            cells = buckets[key]
            row = cells[primary]
            n = row["accepted"] - row["review"]
            errors = row["residual"]
            precision = (n - errors) / n if n else None
            best = max(
                v["caught"]
                for k, v in cells.items()
                if k.endswith("/10") and k != primary
            )
            verdicts[key] = {
                "caught": row["caught"],
                "best_control": best,
                "gain": row["caught"] - best,
                "remaining": n,
                "errors": errors,
                "precision": precision,
                "coverage": n / (80 * (len(apps) if app == "all" else 1)),
            }
    gains = [verdicts[a + "/partial"]["gain"] for a in apps]
    gates = {
        "aggregate": verdicts["all/partial"]["gain"] > 0,
        "no_local_loss": min(gains) >= 0,
        "two_improvements": sum(g > 0 for g in gains) >= 2,
        "complete": all(verdicts[a + "/complete"]["gain"] >= 0 for a in apps),
        "partial_precision": all(
            v["precision"] is None or v["precision"] >= 0.98
            for k, v in verdicts.items()
            if k.endswith("/partial")
        ),
        "disjoint": buckets["all/disjoint"][primary]["accepted"] == 0,
    }
    return verdicts, gates


def score():
    t = transfer
    root = t.ROOT
    pin = read(t.PLAN)
    links = read(root / "proposals.json")
    require(
        pin == t.pin() and links == json.loads(json.dumps(t.freeze())), "Index or links"
    )
    with t.reviewer():
        pairs = inputs()
        spec = plan(pairs)
        binding = read(root / "proposals.seal")
        require(
            spec == read(root / "nli-plan.json")
            and binding
            == {
                "plan": digest(root / "nli-plan.json"),
                "links": digest(root / "proposals.json"),
            }
            and read(root / "seal.json")
            == {"plan": binding["plan"], "scores": digest(root / "scores.json")},
            "Prediction seals",
        )
    raw = read(root / "scores.json")
    scores = check_scores(pairs, spec, raw)
    buckets = defaultdict(lambda: defaultdict(Counter))
    panels = set()
    for _, key, ranks, texts, x, y in t.panels():
        app, block, view = key.split("/")
        require(
            block == "0"
            and len(x) == len(y) == 80
            and len(set(x) & set(y)) == pin["views"][view]
            and key not in panels,
            "Overlap",
        )
        panels.add(key)
        stats = inspect_panel(
            ranks, {p: scores[pair] for p, pair in texts.items()}, x, y
        )
        for group in (app, "all"):
            for name, c in stats.items():
                buckets[f"{group}/{view}"][name].update(c)
    require(len(panels) == 24 and panels == set(links["panels"]), "Missing panel")
    decisions, gates = decide(buckets, pin["primary"], t.APPS)
    return {
        "plan": digest(t.PLAN),
        "scorer": digest(Path(__file__)),
        "proposal_seal": digest(root / "proposals.seal"),
        "nli_seal": digest(root / "seal.json"),
        "index": links["costs"],
        "unique_pairs": len(pairs),
        "steps": len(pairs) * 2,
        "seconds": raw["seconds"],
        "peak_kib": max(c["kib"] for c in raw["costs"]),
        "events": raw["events"],
        "cells": buckets,
        "decisions": decisions,
        "gates": gates,
        "passed": all(gates.values()),
        "promotion": False,
    }


if __name__ == "__main__":
    with transfer.study():
        print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
