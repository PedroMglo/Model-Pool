"""Reconstruct expected links and unit substitutions independently of edit masks."""

import json
import re
from collections import Counter
from pathlib import Path

import scale_trial as s
import units_diagnostic as diagnostic
from check import HERE, digest, require

REPORT = HERE / "results/scale.json"
FAMILIES = ({"mm", "cm", "m", "km"}, {"mg", "g", "kg"}, {"mL", "ml", "L"}, {"ms", "s"})


def change(a, b):
    # A single run of letters must differ. All surrounding characters are invariant.
    tokens = [re.split("([A-Za-z]+)", x) for x in (a, b)]
    edits = [i for i, (x, y) in enumerate(zip(*tokens, strict=True)) if x != y]
    require(len(edits) == 1, "Multiple edits")
    i = edits[0]
    x, y = [parts[i] for parts in tokens]
    require(any({x, y} <= family for family in FAMILIES), "Unit family")
    require(re.search(r"[1-9][0-9]*\s*$", tokens[0][i - 1]), "Value")
    return x + "->" + y


def audit():
    pin = s.b.read(s.PLAN)
    data = s.b.read(REPORT)
    local = s.b.read(s.LOCAL)["rows"]
    source = dict(local)
    require(
        len(source) == len(local) == len(set(source.values()))
        and digest(s.LOCAL) == pin["input"]
        and data["receipt"] == s.receipt() == s.b.read(s.WORK / "seal"),
        "Seal",
    )
    items = s.blocks(local)
    require(s.b.seal(items) == pin["partition"], "Inventory")
    totals = {}
    changes = Counter()
    for i, item in enumerate(items):
        raw = s.b.read(s.WORK / str(i))
        for view, (left, right) in item["views"].items():
            targets = {v: j for j, v in enumerate(right)}
            truth = {
                (u, targets[source[x]])
                for u, x in enumerate(left)
                if source[x] in targets
            }
            changed = set(range(len(left))) - {u for u, _ in truth}
            excluded = set(range(len(right))) - {v for _, v in truth}
            require(
                changed == (set(item["changed"]) if view == "changed" else set()),
                "Mask",
            )
            for j in excluded:
                changes[change(item["views"]["clean"][1][j], right[j])] += 1
            block = data["blocks"]["global_mmlu"][view][i]
            arms = raw["cases"][view]
            for name in s.t.NAMES:
                result = totals.setdefault(view, {}).setdefault(name, Counter())
                pairs = []
                for arm in (name, name + ".guard"):
                    row = block["methods"][arm]
                    edges = set(map(tuple, arms[arm]["links"]))
                    assigned = {u for u, _ in edges}
                    missing = len({u for u, _ in truth} - assigned)
                    require(
                        len(assigned)
                        == len({v for _, v in edges})
                        == len(edges)
                        == row["accepted"]
                        and len(edges & truth) == row["correct"]
                        and len(truth) == row["available"]
                        and missing == row["missed"]
                        and row["loss"] == missing + 10 * len(edges - truth),
                        "Scores",
                    )
                    pairs.append(edges)
                before, after = pairs
                require(after <= before, "Extra links")
                review = {
                    (u, v)
                    for u, v in before - after
                    if diagnostic.uncertain(left[u], right[v])
                }
                risk = {(u, v) for u, v in after if v in excluded or u in changed}
                stats = {
                    "lost_true": len((before - after) & truth),
                    "review_true": len(review & truth),
                    "review_false": len(review - truth),
                    "changed_accepted": len(risk),
                }
                require(stats == data["queue"][view][i][name], "Queue")
                result.update(stats)
                # Account separately for alterations the guard could not check.
                disputes = {(u, v) for u, v in before if v in excluded or u in changed}
                result.update(
                    {
                        "at_risk_before": len(disputes),
                        "blocked": len(disputes - risk),
                        "unchecked": sum(
                            not (
                                diagnostic._values(left[u]).keys()
                                & diagnostic._values(right[v]).keys()
                            )
                            for u, v in risk
                        ),
                        "correct_after": len(after & truth),
                        "wrong_after": len(after - truth),
                    }
                )
    require(sum(changes.values()) == sum(x[3] for x in pin["layout"]), "All changes")
    return {
        "script": digest(Path(__file__)),
        "study": digest(REPORT),
        "swaps": changes,
        "audit": totals,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
