"""Audit parallel question correspondence, preserving dependence within blocks."""

import json
from collections import Counter
from statistics import median

from belebele import ARMS, BLOCKS, LIMIT, PLAN, PRICE, VIEWS, WORK, inventory, read
from check import HERE, LOCK, digest, require, verify
from paired import interval

TOTALS = (
    "sources",
    "available",
    "accepted",
    "correct",
    "wrong",
    "on_missing",
    "missed",
    "loss",
    "controls",
    "failed",
    "abstained",
    "parity",
    "mismatch",
    "steps",
    "loads",
    "exclusive",
    "unresolved",
    "cold",
)


def classify(a, b, links):
    require(len(a) == len(set(a)) and len(b) == len(set(b)), "Unique keys")
    require(
        len(links) == len({i for i, _ in links}) == len({j for _, j in links}),
        "One to one",
    )
    require(all(0 <= i < len(a) and 0 <= j < len(b) for i, j in links), "Indices")
    truth = set(a) & set(b)
    proposed = {a[i]: b[j] for i, j in links}
    correct = {x for x, y in proposed.items() if x == y}
    wrong = {(x, y) for x, y in proposed.items() if x != y}
    missing = len(proposed.keys() - truth)
    omitted = len(truth - proposed.keys())
    return (
        {
            "sources": len(a),
            "available": len(truth),
            "accepted": len(proposed),
            "correct": len(correct),
            "wrong": len(wrong),
            "on_missing": missing,
            "missed": omitted,
            "loss": PRICE * len(wrong) + omitted,
        },
        correct,
        wrong,
    )


def block(a, b, records):
    require(set(records) == set(ARMS), "Arms")
    counts, hits, errors = {}, {}, {}
    for k, row in records.items():
        stats, hits[k], errors[k] = classify(a, b, row["links"])
        parity = row.get("parity", [])
        counts[k] = {
            **stats,
            "seconds": row["seconds"],
            "controls": row.get("controls", 0),
            "abstained": int(bool(row.get("abstention"))),
            "failed": int(bool(row.get("error"))),
            "error": row.get("error") or row.get("abstention"),
            "steps": row.get("steps", 0),
            "loads": row.get("loads", 0),
            "peak": row.get("peak", 0),
            "parity": len(parity),
            "mismatch": parity.count(False),
            "cold": int(row.get("cold", False)),
        }
    for k, r in counts.items():
        r["exclusive"] = len(
            hits[k] - set.union(*(v for t, v in hits.items() if t != k))
        )
        r["unresolved"] = r["available"] - len(set.union(*hits.values()))
    if not any(counts[k]["failed"] for k in ("adaptive", "guarded", "margin")):
        for sets in (hits, errors):
            require(
                sets["margin"] <= sets["guarded"] <= sets["adaptive"],
                "Guard introduced links",
            )
    return {
        "methods": counts,
        "margin_vs": {
            k: {
                "gained": len(hits["margin"] - hits[k]),
                "lost": len(hits[k] - hits["margin"]),
                "added_errors": len(errors["margin"] - errors[k]),
                "removed_errors": len(errors[k] - errors["margin"]),
                "common_errors": len(errors["margin"] & errors[k]),
            }
            for k in ARMS
            if k != "margin"
        },
    }


def ratio(x, y):
    return x / y if y else None


def aggregate(rows):
    total = {
        k: sum(r[k] for r in rows) if all(r[k] is not None for r in rows) else None
        for k in TOTALS
    }
    durations = [r["seconds"] for r in rows]
    seconds = sum(durations)
    return {
        **total,
        "precision": ratio(total["correct"], total["accepted"]),
        "coverage": ratio(total["accepted"], total["sources"]),
        "recall": ratio(total["correct"], total["available"]),
        "pass_blocks": sum(
            r["accepted"] > 0 and 100 * r["correct"] >= 98 * r["accepted"] for r in rows
        ),
        "seconds": seconds,
        "seconds_per_correct": ratio(seconds, total["correct"]),
        "first_seconds": sum(r["seconds"] for r in rows if r["cold"]),
        "p50": median(durations),
        "p95": max(durations),
        "peak": max(r["peak"] for r in rows)
        if all(r["peak"] is not None for r in rows)
        else None,
        "errors": dict(Counter(r["error"] for r in rows if r["error"])),
    }


def summarize(blocks):
    methods = {k: aggregate([r["methods"][k] for r in blocks]) for k in ARMS}
    pairs = {}
    for k in ARMS:
        if k == "margin":
            continue
        sums = Counter()
        differences = []
        for i, r in enumerate(blocks):
            sums.update(r["margin_vs"][k])
            m = r["methods"]
            differences.append((i, m[k]["loss"] - m["margin"]["loss"], m[k]["sources"]))
        pairs[k] = {
            **sums,
            "saved": sum(d for _, d, _ in differences),
            "saved_per_source": sum(d for _, d, _ in differences)
            / sum(n for _, _, n in differences),
            "interval": interval(differences)
            if not methods[k]["failed"] and not methods["margin"]["failed"]
            else None,
        }
    return {"methods": methods, "margin_vs": pairs, "blocks": blocks}


def score():
    verify()
    plan = read(PLAN)
    receipt = read(WORK / "seal")
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(HERE / "belebele.py")
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and digest(PLAN) == receipt["plan"]
        and receipt["files"]
        == {str(i): digest(WORK / f"{i}.json") for i in range(BLOCKS)},
        "Seal",
    )
    groups, _ = inventory()
    from model_pool_mcp.qualification import seal

    require(plan["partition"] == seal(groups), "Groups")
    data = [read(WORK / f"{i}.json") for i in range(BLOCKS)]
    require(
        all(row["seconds"] < LIMIT and set(row["cases"]) == set(VIEWS) for row in data),
        "Budget",
    )
    return {
        "protocol": LOCK,
        "plan": digest(PLAN),
        "seal": digest(WORK / "seal"),
        "stdio": sorted({row["protocol"] for row in data}),
        "elapsed": [row["seconds"] for row in data],
        "results": {
            v: summarize(
                [block(*groups[i][v], row["cases"][v]) for i, row in enumerate(data)]
            )
            for v in VIEWS
        },
        "scope": "Real MCP align calls plus lexical reference by evaluator. Each control shares the same blocks. A failure returns no decisions and loses available links. Only compare loss on failure-free methods. Positive saved is better for margin. Eight blocks, p95 is maximum. Selection, independent verification, prohibited actions, download attempts and full leakage coverage not measured.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
