"""Audit all MCP calls before disclosing held-out accuracy and marginal effects."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import choice_transfer as t
import reciprocal_score as score
from check import LOCK, digest, require
from squad_context import read

from model_pool_mcp.qualification import seal


def assess(outcomes):
    metric = score.measure(outcomes)
    metric["f1"] = 2 * metric["correct"] / (metric["available"] + metric["accepted"])
    return metric


def passes(row):
    return (
        row["f1"] >= 0.8
        and row["coverage"] >= 0.5
        and bool(row["precision"] and row["precision"] >= 0.98)
    )


def table(results):
    return {
        arm: {
            app: [view for view in t.VIEWS if not passes(items[view]["methods"][arm])]
            for app, items in results.items()
            if app != "pooled"
        }
        for arm in [*t.ARMS, "lexical"]
    }


def count_pass(failures):
    return sum(
        not (set(failed) & {"complete", "missing"}) for failed in failures.values()
    )


def conflicts(left, right, outputs):
    """Partition by the two individual proposals before scoring any team."""
    links = {k: dict(r["links"]) for k, r in outputs.items()}
    result = defaultdict(Counter)
    for i, source in enumerate(left):
        x, y = (links[k].get(i) for k in t.bitext.ENCODERS)
        if x is None and y is None:
            label = "neither"
        elif x is None or y is None:
            label = "one"
        elif x == y:
            label = "agree"
        else:
            label = "disagree"
        bucket = result[label]
        bucket["cases"] += 1
        valid = {j for j in (x, y) if j is not None and right[j] == source}
        bucket["either_correct"] += bool(valid)
        bucket["both_wrong"] += x is not None and y is not None and not valid
        bucket["available"] += source in right
        for arm in ("cascade", "assignment", "adaptive", "consensus", "dual_cosine"):
            j = links[arm].get(i)
            hit = j is not None and right[j] == source
            bucket[arm + ".correct"] += hit
            bucket[arm + ".new_correct"] += hit and not valid
            bucket[arm + ".lost"] += bool(valid) and not hit
            bucket[arm + ".wrong"] += j is not None and not hit
            bucket[arm + ".withheld_available"] += j is None and source in right
    return result


def efficiency(samples, correct):
    elapsed = [r["seconds"] * 1000 for r in samples]
    require(len(samples) in (2, 6), "Latency sample")
    return {
        "p50_ms": median(elapsed),
        "p95_ms": max(elapsed),
        "peak_kib": max(r["peak"] for r in samples),
        "total_ms": sum(elapsed),
        "ms_per_correct": sum(elapsed) / correct if correct else None,
    }


def report():
    pin = t.pin()
    receipt = read(t.WORK / "seal")
    require(pin == read(t.PLAN) and receipt["plan"] == digest(t.PLAN), "Study changed")
    _, _, cases = t.inventory()
    require(pin["partition"] == seal(cases), "Changed inventory")
    counts = Counter()
    protocols = set()
    observations = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    costs = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    timings = []
    disagreements = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    for idx, (case, sha) in enumerate(zip(cases, receipt["files"], strict=True)):
        file = t.WORK / f"{idx}.json"
        require(digest(file) == sha, "Changed prediction")
        row = read(file)
        app, block, view, a, b = case
        require(
            0 < row["seconds"] <= t.LIMIT
            and row["case"] == seal(case)
            and len(a) == 80
            and len(b) == (64 if view == "missing" else 80)
            and len(set(a) & set(b)) == t.VIEWS[view],
            "View",
        )
        timings.append(row["seconds"])
        protocols.add(row["protocol"])
        require(set(row["outputs"]) == set(t.ARMS) | {"lexical"}, "Alternatives")
        for arm, item in row["outputs"].items():
            statuses = score.actions(a, b, item["links"])
            for name in (app, "pooled"):
                observations[name][view][arm].extend(statuses)
            if arm == "lexical":
                continue
            parity = (
                3
                if not block and arm in ("cascade", "assignment") and view != "partial"
                else 0
            )
            loads = item["loads"]
            expected = (
                [2]
                if arm in t.bitext.ENCODERS or arm.endswith("-centered")
                else [2, 4]
                if arm in ("cascade", "assignment")
                else [4]
            )
            require(
                loads in expected
                and item["steps"] == 1 + loads // 2 * (9 if view == "missing" else 10)
                and 0 < item["peak"] <= pin["policy"]["max_mib"] * 1024
                and 0 < item["seconds"] <= pin["policy"]["max_seconds"]
                and item["parity"] == parity
                and item["denials"] == 2
                and bool(item["links"]) != bool(item.get("abstention")),
                "Execution audit",
            )
            counts.update(
                {
                    "preview": 1,
                    "analyze": 1,
                    "denials": 2,
                    "parity": parity,
                    "abstentions": int(not item["links"]),
                }
            )
            for name in (app, "pooled"):
                costs[name][view][arm].append(
                    {k: v for k, v in item.items() if k != "links"}
                )
        for label, totals in conflicts(a, b, row["outputs"]).items():
            for name in (app, "pooled"):
                disagreements[name][view][label].update(totals)
    require(
        len(protocols) == 1 and counts["analyze"] == 162 and counts["parity"] == 36,
        "Calls",
    )
    results = {}
    for app, views in observations.items():
        results[app] = {}
        for view, arms in views.items():
            results[app][view] = {
                "methods": {k: assess(v) for k, v in arms.items()},
                "conflicts": disagreements[app][view],
                "assignment_vs": {
                    k: score.contrast(arms["assignment"], v)
                    for k, v in arms.items()
                    if k != "assignment"
                },
                "costs": costs[app][view],
                "efficiency": {
                    k: efficiency(rows, arms[k].count("ok"))
                    for k, rows in costs[app][view].items()
                },
            }
    failures = table(results)
    return {
        "protocol": LOCK,
        "receipt": receipt,
        "scorer": digest(Path(__file__)),
        "counts": counts,
        "case_seconds": timings,
        "max_elapsed": max(timings),
        "transport": next(iter(protocols)),
        "failed_views": failures,
        "pass_both": {k: count_pass(v) for k, v in failures.items()},
        "results": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
