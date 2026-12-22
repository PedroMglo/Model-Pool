"""Explore inconsistent unit spelling after seeing the results. No policy change."""

import json
import re
from collections import Counter
from pathlib import Path

import units_audit as audit
import units_trial as t
from check import HERE, digest, require

from model_pool_mcp.quantities import _values

TOKEN = re.compile(r"[+\-−]?[0-9]+(?:[.,][0-9]+)?")


def numbers(text):
    def canonical(number):
        sign = "-" if number.startswith(("-", "−")) else ""
        whole, _, fraction = number.lstrip("+-−").replace(",", ".").partition(".")
        return sign, whole, fraction.rstrip("0")

    return Counter(canonical(x) for x in TOKEN.findall(text))


def uncertain(left, right):
    a, z = _values(left), _values(right)
    common = a.keys() & z.keys()
    differences = [k for k in common if a[k] != z[k]]
    # Keep conflicts such as 5 kg vs 5 g even if all the digits coincide.
    return (
        bool(differences)
        and numbers(left) == numbers(right)
        and all(
            Counter(a[k]) < Counter(z[k]) or Counter(z[k]) < Counter(a[k])
            for k in differences
        )
    )


def score():
    data = t.b.read(audit.REPORT)
    items = t.blocks(t.b.read(t.LOCAL)["rows"])
    require(
        t.receipt() == data["receipt"] == t.b.read(t.WORK / "seal")
        and t.b.seal(items) == t.b.read(t.PLAN)["partition"],
        "Inventory",
    )
    totals = {}
    for i, item in enumerate(items):
        rows = t.b.read(t.WORK / str(i))["cases"]
        for view, arms in rows.items():
            left, right = item["views"][view]
            truth, _ = audit.labels(item, view)
            for name in t.NAMES:
                before, after = (
                    set(map(tuple, arms[key]["links"]))
                    for key in (name, name + ".guard")
                )
                removed = before - after
                disputed = {(u, v) for u, v in removed if uncertain(left[u], right[v])}
                count = totals.setdefault(view, {}).setdefault(name, Counter())
                count.update(
                    {
                        "removed": len(removed),
                        "flagged": len(disputed),
                        "flagged_true": len(disputed & truth),
                        "flagged_wrong": len(disputed - truth),
                        "remaining_wrong": len(after - truth),
                        "other_exclusions_true": len((removed - disputed) & truth),
                    }
                )
    source = t.b.read(HERE / "results/commerce.json")
    require(source["receipt"] == t.c.receipt(), "Development")
    groups, _, _ = t.c.inventory()
    checks = Counter()
    for view, cols in t.accounting().items():
        keys = groups[9]["cases"][view]
        initial = t.b.read(t.c.WORK / "9")["cases"][view]["review"]["links"]
        for link in initial:
            u, v = link["source_index"], link["target_index"]
            if keys[0][u] != keys[1][v]:
                checks["prior_errors"] += 1
                checks["relaxed"] += int(uncertain(cols[0][5 * u], cols[1][5 * v]))
    return {
        "script": digest(Path(__file__)),
        "study": digest(audit.REPORT),
        "inputs": digest(t.PLAN),
        "guard": digest(HERE.parent / "src/model_pool_mcp/quantities.py"),
        "results": totals,
        "known": checks,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
