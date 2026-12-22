"""Evaluate the frozen review queue separately from automatic decisions."""

import json
import time
from collections import Counter

import scale_trial as s
import units_diagnostic as diagnostic
import units_score as scoring
from check import LOCK, require


def review(item, view, arms):
    left, right = item["views"][view]
    order = item["order"]
    changed = set(item["changed"]) if view == "changed" else set()
    truth = {(i, j) for j, i in enumerate(order) if i not in changed}
    result = {}
    for name in s.t.NAMES:
        before, after = (
            set(map(tuple, arms[k]["links"])) for k in (name, name + ".guard")
        )
        require(after <= before, "Proposal")
        lost = before - after
        flagged = {(u, v) for u, v in lost if diagnostic.uncertain(left[u], right[v])}
        result[name] = {
            "lost_true": len(lost & truth),
            "review_true": len(flagged & truth),
            "review_false": len(flagged - truth),
            "changed_accepted": sum(
                order[j] in changed or i in changed for i, j in after
            ),
        }
    return result


def gates(totals):
    clean, changed = [totals[v][s.t.NAMES[0]] for v in ("clean", "changed")]
    return {
        "natural_losses": clean["lost_true"] > 0,
        "all_natural_flagged": clean["lost_true"] == clean["review_true"]
        if clean["lost_true"]
        else None,
        "no_wrong_suggestions": clean["review_false"] + changed["review_false"] == 0,
        "changed_rejected": changed["changed_accepted"] == 0,
    }


def score():
    start = time.monotonic()
    pin = s.b.read(s.PLAN)
    receipt = s.receipt()
    require(s.freeze() == pin and s.b.read(s.WORK / "seal") == receipt, "Seal")
    blocks = {}
    times = []
    queue = {}
    for i, item in enumerate(s.blocks(s.b.read(s.LOCAL)["rows"])):
        data = s.b.read(s.WORK / str(i))
        require(
            data["protocol"] == "2025-11-25"
            and data["cases"].keys() == item["views"].keys()
            and data["elapsed"]
            >= sum(r["seconds"] for x in data["cases"].values() for r in x.values()),
            "Protocol",
        )
        times.append(data["elapsed"])
        for view, rows in data["cases"].items():
            blocks.setdefault(view, []).append(scoring.block(item, view, rows))
            queue.setdefault(view, []).append(review(item, view, rows))
    results = {v: scoring.summarize(items) for v, items in blocks.items()}
    totals = {}
    for view, groups in queue.items():
        totals[view] = {}
        for name in s.t.NAMES:
            tally = Counter()
            for group in groups:
                tally.update(group[name])
            require(
                tally["lost_true"] == results[view]["effects"][name]["lost"], "Lost"
            )
            totals[view][name] = dict(tally)
    require(max(times) + time.monotonic() - start < pin["timeout"], "Budget")
    return {
        "lock": LOCK,
        "receipt": receipt,
        "elapsed": times,
        "blocks": {"global_mmlu": blocks},
        "results": {"global_mmlu": results},
        "queue": queue,
        "totals": totals,
        "gates": gates(totals),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
