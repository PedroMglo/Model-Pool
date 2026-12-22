"""Independently recount record decisions from line-level links, without embeddings."""

import json
from collections import Counter
from pathlib import Path

import commerce_trial as c
from check import HERE, digest, require

REPORT = HERE / "results/commerce.json"


def groups(fields):
    """Diagnose whether a field permutation covers exactly one destination."""
    by_line = dict(fields)
    require(
        len(fields) == len(by_line) == len(set(by_line.values())), "Duplicated evidence"
    )
    pairs = set()
    for i in {u // 4 for u in by_line}:
        targets = [by_line.get(4 * i + j) for j in range(4)]
        if None not in targets and len({v // 4 for v in targets}) == 1:
            pairs.add((i, targets[0] // 4))
    return pairs


def reindex(entries):
    edges = set()
    for entry in entries:
        x, y = entry["heading_lines"]
        require(x % 5 == 1 and y % 5 == 1, "Heading position")
        require(
            all(0 < u - x <= 4 and 0 < v - y <= 4 for u, v in entry["line_pairs"]),
            "Span",
        )
        for u, v in entry["line_pairs"]:
            edges.add((u - 2 - x // 5, v - 2 - y // 5))
    result = groups(edges)
    require(len(result) == len(entries), "Missing support")
    return result


def unopposed(edges):
    return {
        (i, j) for i, j in edges if all(i != a and j != z for a, z in edges - {(i, j)})
    }


def recount(keys, pairs):
    a, z = keys
    truth = {(i, j) for i, x in enumerate(a) for j, y in enumerate(z) if x == y}
    require(
        len({i for i, _ in pairs}) == len({j for _, j in pairs}) == len(pairs)
        and all(0 <= i < len(a) and 0 <= j < len(z) for i, j in pairs),
        "Assignment",
    )
    unused = set(range(len(a))) - {i for i, _ in pairs}
    missed = sum(i in unused for i, _ in truth)
    wrong = len(pairs - truth)
    return {
        "accepted": len(pairs),
        "correct": len(pairs & truth),
        "sources": len(a),
        "available": len(truth),
        "missed": missed,
        "wrong": wrong,
        "on_missing": sum(a[i] not in z for i, _ in pairs),
        "loss": missed + wrong * 10,
    }


def audit():
    pin = c.b.read(c.PLAN)
    report = c.b.read(REPORT)
    require(
        report["receipt"] == c.receipt() == c.b.read(c.WORK / "seal")
        and report["receipt"]["plan"] == digest(c.PLAN),
        "Receipts",
    )
    items, _, _ = c.inventory()
    require(c.b.seal(items) == pin["partition"], "Inventory")
    totals = {}
    for view in c.t.VIEWS:
        summaries = {name: Counter() for name in pin["dataset"]["subjects"]}
        for i, item in enumerate(items):
            keys = item["cases"][view]
            raw = c.b.read(c.WORK / str(i))["cases"][view]
            review = raw["review"]
            solos = {arm: groups(raw[arm]["fields"]) for arm in c.ARMS[1:]}
            initial = reindex(review["links"])
            extra = reindex(review["suggestions"])
            require(
                initial <= solos[c.t.BASE]
                and extra <= solos[c.t.PEER]
                and not initial & extra
                and all(x.get("verified") is False for x in review["suggestions"]),
                "Provenance",
            )
            all_pairs = initial | extra
            threshold = max(3, (max(map(len, keys)) + 7) // 8)
            control = unopposed(set.union(*solos.values()))
            choices = {
                **solos,
                "initial": initial,
                "all_suggestions": all_pairs,
                "conservative": initial if len(initial) < threshold else all_pairs,
                "union": control,
            }
            counts = {name: recount(keys, pairs) for name, pairs in choices.items()}
            row = report["blocks"][view][i]
            require(
                all(val == row["methods"][name] for name, val in counts.items()),
                "Recount",
            )
            summary = summaries[item["subject"]]
            summary.update(
                {
                    "sources": len(keys[0]),
                    "available": counts["initial"]["available"],
                    "suggestions": len(extra),
                    "correct_suggestions": recount(keys, extra)["correct"],
                    "extra_wrong": recount(keys, extra)["wrong"],
                    "conflicts_removed": len(set.union(*solos.values()) - control),
                    "cases": 1,
                }
            )
            for name, val in counts.items():
                summary[name + "_loss"] += val["loss"]
        totals[view] = summaries
    return {
        "adapter": digest(Path(__file__)),
        "report": digest(REPORT),
        "cohorts": totals,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
