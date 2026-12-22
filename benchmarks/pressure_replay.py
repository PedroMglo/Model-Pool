"""Replay the exact same pre-screening proposals before and after the unit fix."""

import json
from collections import Counter
from pathlib import Path

import scale_trial as s
import units_diagnostic as diagnostic
import units_trial as t
from check import HERE, digest, require

from model_pool_mcp import quantities


def evaluate(item, view, arms, name, baseline):
    left, right = item["views"][view]
    altered = set(item["changed"]) if view == "changed" else set()
    truth = {(i, j) for j, i in enumerate(item["order"]) if i not in altered}
    source = arms[name]["links"]
    matches = [
        {
            "source": {"line": i + 1, "text": left[i]},
            "target": {"line": j + 1, "text": right[j]},
        }
        for i, j in source
    ]
    kept, info = quantities.screen(matches, lambda: None)
    current = {
        (pair["source"]["line"] - 1, pair["target"]["line"] - 1) for pair in kept
    }
    prior = set(map(tuple, arms[name + ".guard"]["links"]))
    proposed = set(map(tuple, source))
    if baseline:
        require(
            current == prior and info == arms[name + ".guard"]["audit"],
            "Original screen",
        )
    removed = prior - current
    added = current - prior
    queue = {
        (u, v) for u, v in proposed - current if diagnostic.uncertain(left[u], right[v])
    }
    return {
        "available": len(truth),
        "proposed": len(source),
        "accepted": len(current),
        "correct": len(current & truth),
        "wrong": len(current - truth),
        "removed_true": len(removed & truth),
        "removed_false": len(removed - truth),
        "added_true": len(added & truth),
        "added_false": len(added - truth),
        "review_correct": len(queue & truth),
        "review_wrong": len(queue - truth),
        "uncompared": info["uncompared"],
        "pressure_in_removed": sum(
            "mm Hg" in left[u] or "mm Hg" in right[v] for u, v in removed
        ),
    }


def score():
    fingerprint = digest(Path(quantities.__file__))
    original = t.b.read(HERE / "results/units-diagnostic.json")["guard"]
    baseline = original == fingerprint
    studies = {}
    for trial, study in [(t, "units"), (s, "scale")]:
        plan = t.b.read(trial.PLAN)
        items = trial.blocks(t.b.read(trial.LOCAL)["rows"])
        report = HERE / "results" / (study + ".json")
        require(
            digest(trial.LOCAL) == plan["input"]
            and t.b.seal(items) == plan["partition"]
            and trial.receipt()
            == t.b.read(trial.WORK / "seal")
            == t.b.read(report)["receipt"],
            "Receipt",
        )
        groups = {}
        for i, item in enumerate(items):
            raw = t.b.read(trial.WORK / str(i))
            require(item["views"].keys() == raw["cases"].keys(), "Views")
            for view, arms in raw["cases"].items():
                group = groups.setdefault(view, {})
                for name in t.NAMES:
                    group.setdefault(name, Counter()).update(
                        evaluate(item, view, arms, name, baseline)
                    )
        studies[study] = {"results": groups, "source": digest(report)}
    return {
        "script": digest(Path(__file__)),
        "comparator": fingerprint,
        "original": baseline,
        "studies": studies,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
