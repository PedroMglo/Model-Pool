"""Evaluate the frozen subject transfer, reporting suggestions separately."""

import json
import time
from collections import Counter

import commerce_trial as c
from check import LOCK, require
from paired import interval

t, b, s = c.t, c.b, c.k.old.s
PRIMARY = "all_suggestions"
SOLOS = ("initial", t.BASE, t.PEER)


def checked(entries, fields, review):
    pairs = set()
    for entry in entries:
        i, j = entry["source_index"], entry["target_index"]
        require(
            entry["heading_lines"] == [5 * i + 1, 5 * j + 1]
            and entry["support"] == len(entry["line_pairs"]) == 4
            and (entry.get("verified") is False if review else "verified" not in entry),
            "Entry",
        )
        converted = set()
        for u, w in entry["line_pairs"]:
            require(2 <= u - 5 * i <= 5 and 2 <= w - 5 * j <= 5, "Field range")
            converted.add((u - i - 2, w - j - 2))
        require(len(converted) == 4 and converted <= fields, "Solo field evidence")
        pairs.add((i, j))
    require(len(pairs) == len(entries), "Repeated pair")
    return pairs


def compare(i, view, keys, values, calls):
    require(set(calls) == set(c.ARMS), "Arms")
    main = calls["review"]
    audit = i == 0 and view == "partial"
    sizes = list(map(len, keys))
    n = sum((4 * x + 127) // 128 for x in sizes)
    f = sum((4 * x + 15) // 16 for x in sizes)
    base = 1 + f + sum((x + 15) // 16 for x in sizes)
    for name, row in calls.items():
        require(
            0 < row["peak"] <= 3500 * 1024
            and 0 < row["seconds"] <= 120
            and 0 < row["steps"] <= 64,
            "Budget",
        )
        if name != "review":
            require(
                row["steps"] == 1 + f
                and row["loads"] == n
                and row["controls"] == 2
                and row["parity"] == 3 * int(audit),
                "Control",
            )
    solos = {
        arm: s.replay.original.undo(i, view, keys, 0, calls[arm])
        for arm in (t.BASE, t.PEER)
    }
    initial = checked(main["links"], solos[t.BASE][1], False)
    suggestions = checked(main["suggestions"], solos[t.PEER][1], True)
    reviewed = main["reason"] == "reviewed"
    require(
        not initial & suggestions
        and (not suggestions or reviewed)
        and main["denials"] == 2
        and main["controls"] == 4 * int(audit)
        and main["steps"] == base + f * reviewed
        and main["loads"] == 2 + n * (1 + reviewed)
        and (
            main["reason"]
            == ("reviewed" if main["proposed"] > len(initial) else "all_anchored")
            if initial
            else main["reason"] == "insufficient_alignment_support"
        ),
        "Decision",
    )
    conservative = len(initial) >= 3 and 8 * len(initial) >= max(sizes)
    edges = {
        **s.controls(keys, values),
        **{arm: v[0] for arm, v in solos.items()},
        "union": c.k.old.unopposed(solos[t.BASE][0], solos[t.PEER][0]),
        "initial": initial,
        PRIMARY: initial | suggestions,
        "conservative": initial | suggestions if conservative else initial,
    }
    methods = {name: s.replay.classify(*keys, pairs) for name, pairs in edges.items()}
    active = [main, calls[t.BASE], calls[t.PEER]]
    require(
        sum(item["steps"] for item in active[1:]) <= 64
        and sum(item["seconds"] for item in active[1:]) <= 120,
        "Union",
    )
    charges = {
        arm: {k: row[k] for k in ("steps", "seconds", "loads", "peak")}
        for arm, row in calls.items()
    }
    return {
        "methods": {name: r[0] for name, r in methods.items()},
        "changes": {
            name: s.replay.original.difference(methods, name, PRIMARY)
            for name in methods
            if name != PRIMARY
        },
        "queue": {
            "suggestions": len(suggestions),
            "correct": s.replay.classify(*keys, suggestions)[0]["correct"],
            "peer": int(reviewed),
            "unproductive": int(reviewed and not suggestions),
            "conservative_skips": int(reviewed and not conservative),
            "potential_load_savings": n * int(reviewed and not conservative),
        },
        "charges": charges,
    }


def summarize(blocks):
    def total(items):
        a = Counter()
        for row in items:
            a.update(row)
        return dict(a)

    results = {
        "methods": {
            name: total(x["methods"][name] for x in blocks)
            for name in blocks[0]["methods"]
        },
        "changes": {},
        "queue": total(x["queue"] for x in blocks),
        "charges": {},
    }
    for name in blocks[0]["changes"]:
        change = total(x["changes"][name] for x in blocks)
        change["interval"] = interval(
            [
                (
                    x["subject"],
                    x["changes"][name]["saved"],
                    x["methods"][name]["sources"],
                )
                for x in blocks
            ]
        )
        results["changes"][name] = change
    for name in c.ARMS:
        costs = [x["charges"][name] for x in blocks]
        results["charges"][name] = {
            **total(costs),
            "peak": max(x["peak"] for x in costs),
            "maximum_steps": max(x["steps"] for x in costs),
        }
    return results


def gates(results, blocks):
    partial = results["partial"]
    methods = partial["methods"]
    return {
        "lower_loss": all(
            methods[PRIMARY]["loss"] < r["loss"]
            for name, r in methods.items()
            if name not in (PRIMARY, "conservative")
        ),
        "lower_bound": all(
            partial["changes"][name]["interval"][0] > 0 for name in SOLOS
        ),
        "precision": all(
            100 * x["methods"][PRIMARY]["correct"]
            >= 98 * x["methods"][PRIMARY]["accepted"]
            > 0
            for x in blocks["partial"]
        ),
        "disjoint": results["disjoint"]["methods"][PRIMARY]["accepted"] == 0,
    }


def score():
    start = time.monotonic()
    pin = b.read(c.PLAN)
    receipt = c.receipt()
    require(pin == c.freeze() and b.read(c.WORK / "seal") == receipt, "Seal")
    groups, values, _ = c.inventory()
    blocks = {v: [] for v in t.VIEWS}
    elapsed = []
    for i, group in enumerate(groups):
        block = b.read(c.WORK / str(i))
        require(
            block["protocol"] == "2025-11-25" and set(block["cases"]) == set(t.VIEWS),
            "MCP",
        )
        elapsed.append(block["elapsed"])
        require(
            elapsed[-1]
            >= sum(
                r["seconds"] for case in block["cases"].values() for r in case.values()
            ),
            "Time",
        )
        for view in t.VIEWS:
            row = compare(i, view, group["cases"][view], values, block["cases"][view])
            blocks[view].append({"subject": group["subject"], **row})
    results = {k: summarize(v) for k, v in blocks.items()}
    require(max(elapsed) + time.monotonic() - start < pin["timeout"], "Budget")
    return {
        "lock": LOCK,
        "receipt": receipt,
        "elapsed": elapsed,
        "blocks": blocks,
        "results": results,
        "gates": gates(results, blocks),
        "automatic_suggestions": 0,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
