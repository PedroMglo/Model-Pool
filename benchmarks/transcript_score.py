"""Audit sealed source identities. Public output has counts and timings only."""

from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require
from context_migration import seal
from horizon_trial import save
from transcript_sources import PLAN, WORK, collect, read
from transcript_trial import BUDGET, COUNTER, cases, pin

from examples.transcript_review import review

RESULT = HERE / "results/transcript-review.json"
COSTS = {
    "lexical": (),
    "weak": (),
    "strong": (),
    "e5": ("e5",),
    "mini": ("mini",),
    "agreement": ("e5", "mini"),
    "supported_e5": ("e5",),
    "supported_mini": ("mini",),
    "supported_agreement": ("e5", "mini"),
    "extend_e5": ("e5",),
    "extend_mini": ("mini",),
    "review": ("e5", "mini"),
}


def ratio(a, b):
    return a / b if b else None


def measure(n, truth, links):
    for pairs in (truth, links):
        require(
            n > 0
            and len({i for i, _ in pairs}) == len({j for _, j in pairs}) == len(pairs)
            and all(0 <= i < n and 0 <= j < n for i, j in pairs),
            "Invalid pairs",
        )
    present = {i for i, _ in truth}
    return Counter(
        queries=n,
        present=len(truth),
        correct=len(truth & links),
        wrong=len(links - truth),
        unsupported=sum(i not in present for i, _ in links),
        omitted=n - len(links),
    )


def summarize(row):
    q, p, t, w, u = (
        row[k] for k in ("queries", "present", "correct", "wrong", "unsupported")
    )
    require(
        0 <= t <= p <= q
        and t + w + row["omitted"] == q
        and 0 <= u <= min(w, q - p)
        and 0 <= w - u <= p - t,
        "Invalid confusion counts",
    )
    return {
        **row,
        "coverage": ratio(t + w, q),
        "precision": ratio(t, t + w),
        "recall": ratio(t, p),
        "unsupported_rate": ratio(u, q - p),
        "utility": t - 49 * w,
    }


def wins(rows):
    team = rows["review"]
    if not team["present"]:
        return team["wrong"] == 0
    return (
        team["correct"] * 100 >= 98 * (team["correct"] + team["wrong"])
        and team["correct"] * 100 >= 80 * team["present"]
        and all(
            team["utility"] > row["utility"] for k, row in rows.items() if k != "review"
        )
    )


def audit_case(row, left, right, arms):
    n = len(left)
    require(
        row["plan"] == digest(PLAN)
        and row["input"] == seal([left, right])
        and n == len(right) == row["rows"]
        and set(row["calls"]) == {"e5", "mini"}
        and set(row["decisions"]) == set(arms) == set(COSTS),
        "Mismatched inputs",
    )
    pairs = {}
    for arm, call in row["calls"].items():
        require(
            0 < call["seconds"] <= BUDGET["max_seconds"]
            and 0 < call["peak"] <= BUDGET["max_mib"] * 1024
            and call["steps"] == 1 + 2 * ((n + 15) // 16)
            and call["loads"] == 2
            and len(call["evidence"]) == 64
            and call["links"],
            "Missing model or evidence",
        )
        pairs[arm] = {tuple(p) for p in call["links"]}
        require(len(pairs[arm]) == len(call["links"]), "Duplicate model link")
    computed = review(left, right, **pairs)
    require(
        all(
            sorted(map(list, pairs)) == row["decisions"][arm]
            for arm, pairs in computed.items()
        ),
        "Decision differs on replay",
    )
    return computed


def score():
    plan = read(PLAN)
    require(pin() == plan, "Plan drift")
    frozen = read(WORK / "sealed.json")
    key = read(WORK / "truth.json")
    groups, missing = collect()
    require(
        frozen["truth"] == seal(key)
        and frozen["plan"] == digest(PLAN)
        and len(key) == 66
        and key.keys() == frozen["predictions"].keys()
        and frozen["inventory"]
        == {
            "missing": missing,
            "groups": [
                [lang, len(v), len(v) % 2] for (lang, _), v in sorted(groups.items())
            ],
        },
        "Inventory drift",
    )
    totals = defaultdict(lambda: defaultdict(Counter))
    by_group = defaultdict(lambda: defaultdict(Counter))
    delta = defaultdict(lambda: defaultdict(Counter))
    prices = defaultdict(lambda: defaultdict(Counter))
    peak = 0
    seen = set()
    batches = {}
    for name, left, right, truth in cases(groups):
        require(
            name not in seen and key[name] == sorted(map(list, truth)), "Truth drift"
        )
        seen.add(name)
        path = WORK / "predictions" / (name + ".json")
        require(digest(path) == frozen["predictions"][name], "Prediction drift")
        row = read(path)
        proposals = audit_case(row, left, right, plan["arms"])
        lang, group, _fold, mix = name.split("-")
        cell = f"{lang}-{mix}"
        calls = row["calls"]
        native = row["lexical_and_review_seconds"]
        require(0 < native <= BUDGET["max_seconds"], "Missing lexical cost")
        peak = max(peak, *(record["peak"] for record in calls.values()))
        batches[name] = {
            "calls": {
                k: {
                    f: value[f]
                    for f in ("seconds", "steps", "loads", "peak", "evidence")
                }
                for k, value in calls.items()
            },
            "native": native,
            "rows": len(left),
            "present": len(truth),
            "counts": {},
        }
        for arm, pairs in proposals.items():
            counts = measure(len(left), truth, pairs)
            batches[name]["counts"][arm] = [
                counts[k] for k in ("correct", "wrong", "unsupported")
            ]
            totals[cell][arm].update(counts)
            by_group[cell, group][arm].update(counts)
            add = proposals["review"] - pairs
            remove = pairs - proposals["review"]
            delta[cell][arm].update(
                recovered=len(truth & add),
                introduced=len(add - truth),
                lost=len(truth & remove),
                prevented=len(remove - truth),
            )
            use = [calls[k] for k in COSTS[arm]]
            seconds = sum(m["seconds"] for m in use)
            if arm not in {"e5", "mini", "agreement"}:
                seconds += native
            steps = sum(m["steps"] for m in use)
            require(
                seconds <= BUDGET["max_seconds"] and steps <= BUDGET["max_steps"],
                "Shared budget",
            )
            prices[cell][arm].update(
                seconds=seconds, steps=steps, loads=sum(m["loads"] for m in use)
            )
    require(
        seen == key.keys()
        and set(totals)
        == {f"{lang}-{mix}" for lang in ("pt", "en") for mix in COUNTER},
        "Incomplete comparison",
    )
    result = {}
    for cell, raw in totals.items():
        rows = {k: summarize(v) for k, v in raw.items()}
        group_rows = [
            {k: summarize(r) for k, r in v.items()}
            for (c, _), v in by_group.items()
            if c == cell
        ]
        for k, r in rows.items():
            d = delta[cell][k]
            require(
                r["correct"] + d["recovered"] - d["lost"] == rows["review"]["correct"]
                and r["wrong"] + d["introduced"] - d["prevented"]
                == rows["review"]["wrong"],
                "Marginal drift",
            )
        result[cell] = {
            "arms": rows,
            "review_minus_arm": dict(delta[cell]),
            "costs": dict(prices[cell]),
            "groups": len(group_rows),
            "groups_meeting_rule": sum(wins(r) for r in group_rows),
            "meets_rule": wins(rows),
        }
    return {
        "protocol": LOCK,
        "plan": digest(PLAN),
        "sealed": digest(WORK / "sealed.json"),
        "scorer": digest(Path(__file__)),
        "inventory": frozen["inventory"],
        "batches": batches,
        "count_columns": ["correct", "wrong", "unsupported"],
        "mcp_calls": {"analyze": len(seen) * 2, "preview": len(seen) * 2},
        "max_worker_kib": peak,
        "cells": result,
        "all_conditions": all(r["meets_rule"] for r in result.values()),
        "cost_scope": "Measured serial analyze times plus the same joint lexical and review pass for every lexical arm. Model agreement sums the two calls. Shared speech recognition, preparation, preview, grant handling, process startup of the server and scoring excluded. Incremental comparison over archived ASR only.",
        "scope": plan["scope"],
    }


if __name__ == "__main__":
    data = score()
    if RESULT.exists():
        require(read(RESULT) == data, "Report drift")
    else:
        save(RESULT, data)
    print("Verified", digest(RESULT))
