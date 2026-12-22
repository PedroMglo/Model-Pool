"""Independent recount from original strings, target permutation and MCP indices."""

import json
import re
from collections import Counter
from pathlib import Path

import units_trial as t
from check import HERE, digest, require

REPORT = HERE / "results/units.json"
b = t.b


def labels(item, view):
    left, right = item["views"][view]
    src, dst = item["views"]["clean"]
    require(src == left and sorted(item["order"]) == list(range(len(left))), "Ordering")
    truth = set()
    changed = set()
    for j, (a, z) in enumerate(zip(dst, right, strict=True)):
        i = item["order"][j]
        if a == z:
            truth.add((i, j))
            continue
        baseline = re.split(r"([0-9]+)", a)
        revised = re.split(r"([0-9]+)", z)
        edits = [(p, q) for p, q in zip(baseline, revised, strict=True) if p != q]
        require(
            len(edits) == 1 and int(edits[0][1]) == 1 + int(edits[0][0]),
            "Single increment",
        )
        changed.add(i)
    require(changed == (set(item["changed"]) if view == "changed" else set()), "Mask")
    return truth, changed


def audit():
    pin = b.read(t.PLAN)
    data = b.read(REPORT)
    items = t.blocks(b.read(t.LOCAL)["rows"])
    require(
        b.seal(items) == pin["partition"]
        and digest(t.LOCAL) == pin["input"]
        and data["receipt"] == t.receipt() == b.read(t.WORK / "seal"),
        "Seal",
    )
    results = {}
    for j, item in enumerate(items):
        source = item["name"]
        sample = b.read(t.WORK / str(j))
        for view, rows in sample["cases"].items():
            truth, changed = labels(item, view)
            record = data["blocks"][source][view][item["i"]]
            summary = results.setdefault(source, {}).setdefault(view, {})
            for name in t.NAMES:
                result = summary.setdefault(name, Counter())
                sets = []
                for arm in (name, name + ".guard"):
                    pairs = set(map(tuple, rows[arm]["links"]))
                    expected = record["methods"][arm]
                    assigned = {u for u, _ in pairs}
                    omitted = sum(u not in assigned for u, _ in truth)
                    require(
                        len(pairs)
                        == len(assigned)
                        == len({v for _, v in pairs})
                        == expected["accepted"]
                        and len(truth) == expected["available"]
                        and len(pairs & truth) == expected["correct"]
                        and expected["loss"] == 10 * len(pairs - truth) + omitted,
                        "Score",
                    )
                    sets.append(pairs)
                base, guard = sets
                removed = base - guard
                require(not guard - base, "Reassignment")
                result.update(
                    {
                        "sources": len(item["order"]),
                        "alterations": len(changed),
                        "altered_source_matches_before": sum(
                            u in changed for u, v in base
                        ),
                        "altered_source_matches_after": sum(
                            u in changed for u, v in guard
                        ),
                        "correct_lost": len(truth & removed),
                        "false_prevented": len(removed - truth),
                        "strictly_better_blocks": int(
                            record["methods"][name + ".guard"]["loss"]
                            < record["methods"][name]["loss"]
                        ),
                    }
                )
    known = b.read(t.WORK / str(len(items)))["cases"]
    groups, _, _ = t.c.inventory()
    for view, rows in known.items():
        keys = groups[9]["cases"][view]
        for arm, label in [
            ("record_review", "before"),
            ("record_review.guard", "after"),
        ]:
            edges = set()
            for group in ("links", "suggestions"):
                for entry in rows[arm][group]:
                    x, y = entry["heading_lines"]
                    require(
                        x % 5 == 1
                        and y % 5 == 1
                        and len(entry["line_pairs"]) == 4
                        and all(
                            0 < u - x <= 4 and 0 < v - y <= 4
                            for u, v in entry["line_pairs"]
                        ),
                        "Span",
                    )
                    edges.add((x // 5, y // 5))
            result = data["accounting"][view][label]
            require(
                len(edges) == result["accepted"]
                and sum(keys[0][x] == keys[1][y] for x, y in edges)
                == result["correct"],
                "Recount",
            )
    return {
        "adapter": digest(Path(__file__)),
        "report": digest(REPORT),
        "cohorts": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
