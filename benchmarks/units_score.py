"""Identify the marginal effect of the measurement screen on exactly paired outputs."""

import json
import time
from collections import Counter

import units_trial as t
from check import LOCK, require

b, s = t.b, t.k.old.s
PRIMARY = t.ARMS[1]


def verify_screen(base, guard):
    before = set(map(tuple, base["links"]))
    after = set(map(tuple, guard["links"]))
    require(
        after <= before and all(base[k] == guard[k] for k in ("steps", "loads")),
        "Reassignment",
    )
    if after:
        audit = guard["audit"]
        blocked = {
            (x["source_line"] - 1, x["target_line"] - 1) for x in audit["conflicts"]
        }
        require(
            blocked == before - after
            and len(blocked) == len(audit["conflicts"])
            and audit["proposals"]
            == len(before)
            == audit["compared"] + audit["uncompared"]
            and len(blocked) <= audit["compared"] <= len(before)
            and all(x["dimensions"] for x in audit["conflicts"]),
            "Veto trace",
        )
        return {
            "screened": audit["compared"],
            "no_measure": audit["uncompared"],
            "unknown": 0,
        }
    require(
        guard.get("reason")
        == ("insufficient_alignment_support" if before else "ambiguous_alignment"),
        "Abstention",
    )
    return {"screened": 0, "no_measure": 0, "unknown": len(before)}


def block(item, view, rows):
    require(set(rows) == set(t.ARMS), "Arms")
    cols = item["views"][view]
    order = item["order"]
    changed = set(item["changed"]) if view == "changed" else set()
    keys = [
        list(range(len(order))),
        [j if j not in changed else j + len(order) for j in order],
    ]
    pairs = {
        "lexical": set(map(tuple, b.bitext.lexical(*cols))),
        "exact": s.exact(*cols),
        "defer": set(),
    }
    costs = {}
    for arm, row in rows.items():
        parity = 3 * int(arm == PRIMARY and view == "clean" and item["i"] == 0)
        encoders = 2 if arm.startswith("consensus") else 1
        require(
            row["parity"] == parity
            and row["denials"] == 2
            and row["loads"] == 2 * encoders
            and row["steps"] == 1 + 2 * encoders * ((len(order) + 15) // 16) <= 64
            and 0 < row["peak"] <= 3500 * 1024
            and 0 < row["seconds"] <= 120
            and len(row["links"]) == len(set(map(tuple, row["links"]))),
            "Accounting",
        )
        costs[arm] = {
            k: row[k]
            for k in ("steps", "loads", "peak", "seconds", "denials", "parity")
        }
        pairs[arm] = set(map(tuple, row["links"]))
    methods = {name: s.replay.classify(*keys, edges) for name, edges in pairs.items()}
    effects = {}
    for name in t.NAMES:
        guard = name + ".guard"
        effects[name] = {
            **verify_screen(rows[name], rows[guard]),
            **s.replay.original.difference(methods, name, guard),
        }
    return {
        "methods": {name: r[0] for name, r in methods.items()},
        "costs": costs,
        "effects": effects,
    }


def summarize(blocks):
    result = {}
    for section in ("methods", "effects", "costs"):
        result[section] = {}
        for name in blocks[0][section]:
            tally = Counter()
            for item in blocks:
                tally.update(item[section][name])
            if section == "costs":
                tally["peak"] = max(item[section][name]["peak"] for item in blocks)
            result[section][name] = dict(tally)
    return result


def gates(results):
    views = [r for group in results.values() for r in group.values()]
    changed = [g["changed"] for g in results.values() if "changed" in g]
    return {
        "no_lost": all(x["effects"][t.NAMES[0]]["lost"] == 0 for x in views),
        "two_sources": sum(x["effects"][t.NAMES[0]]["prevented"] > 0 for x in changed)
        >= 2,
        "precision": all(
            100 * x["methods"][PRIMARY]["correct"]
            >= 98 * x["methods"][PRIMARY]["accepted"]
            > 0
            for x in views
        ),
        "lower_loss": bool(changed)
        and all(
            x["methods"][PRIMARY]["loss"] < x["methods"][arm]["loss"]
            for x in changed
            for arm in t.NAMES
        ),
    }


def accounting(cases):
    groups, _, _ = t.c.inventory()
    prior = b.read(t.c.WORK / "9")["cases"]
    output = {}
    for view, rows in cases.items():
        keys = groups[9]["cases"][view]
        before = rows["record_review"]
        guard = rows["record_review.guard"]
        require(
            all(
                prior[view]["review"][k] == before[k]
                for k in ("links", "suggestions", "reason", "loads", "steps")
            ),
            "Original",
        )
        for key in ("links", "suggestions"):
            require(all(x in before[key] for x in guard[key]), "Field drift")

        def count(row, keys=keys):
            return s.replay.classify(
                *keys,
                {
                    (p["source_index"], p["target_index"])
                    for group in ("links", "suggestions")
                    for p in row[group]
                },
            )[0]

        output[view] = {
            "before": count(before),
            "after": count(guard),
            "reason": guard["reason"],
            "audit": guard.get("audit"),
            "timing": [
                {k: r[k] for k in ("steps", "loads", "seconds")}
                for r in (before, guard)
            ],
        }
    return output


def score():
    start = time.monotonic()
    pin = b.read(t.PLAN)
    receipt = t.receipt()
    require(pin == t.freeze() and receipt == b.read(t.WORK / "seal"), "Seal")
    layout = t.blocks(b.read(t.LOCAL)["rows"])
    blocks = {}
    times = []
    for j in range(len(layout) + 1):
        data = b.read(t.WORK / str(j))
        require(
            data["protocol"] == "2025-11-25"
            and data["elapsed"]
            >= sum(r["seconds"] for x in data["cases"].values() for r in x.values()),
            "Time",
        )
        times.append(data["elapsed"])
        if j == len(layout):
            known = accounting(data["cases"])
            continue
        item = layout[j]
        require(item["views"].keys() == data["cases"].keys(), "Views")
        for view, rows in data["cases"].items():
            blocks.setdefault(item["name"], {}).setdefault(view, []).append(
                block(item, view, rows)
            )
    results = {
        name: {v: summarize(group) for v, group in items.items()}
        for name, items in blocks.items()
    }
    require(max(times) + time.monotonic() - start < pin["timeout"], "Budget")
    return {
        "lock": LOCK,
        "receipt": receipt,
        "blocks": blocks,
        "results": results,
        "elapsed": times,
        "accounting": known,
        "gates": gates(results),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
