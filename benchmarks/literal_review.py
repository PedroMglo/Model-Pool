"""Replay a literal-conflict flag against sealed alignments without model calls."""

import json
import sys
from collections import defaultdict

import choice_transfer
import dense_trial
import reciprocal_score as score
from check import HERE, LOCK, digest, require, verify
from squad_context import read

from examples.alignment_review import conflicts
from model_pool_mcp.qualification import seal

PLAN = HERE / "literal-review-plan.json"
COHORTS = {"choice-transfer": choice_transfer, "dense": dense_trial}
MODES = ("code", "number", "either")


def plan():
    return {
        "protocol": LOCK,
        "reviewer": digest(HERE.parent / "examples/alignment_review.py"),
        "script": digest(HERE / "literal_review.py"),
        "studies": {
            name: digest(HERE / "results" / f"{name}.json") for name in COHORTS
        },
        "design": (
            "Exploratory only. Known shared failure in choice-transfer prompted the rule. "
            "Reuse dense as a separate previously measured population. All methods, views "
            "and origins. Compare uppercase codes, integer tokens and either discrepancy. "
            "Both sides must contain that token type. Flag for review only. "
            "Score withholding each flagged link with prior 10:1 error vs omission loss. "
            "Primary descriptive endpoint: fewer errors without lost correct links for "
            "centered E5 on partial lists in each dense application. No qualification."
        ),
    }


def controls():
    for a, b, expected in (
        ("Open AAA 41", "Abrir BBB 42", ("code", "number")),
        ("Open ABC", "Abrir DEF", ("code",)),
        ("3 ABC 4", "4 3 ABC", ()),
        ("ABC ABC 4", "ABC 4", ("code",)),
        ("Open ABC", "Abrir", ()),
        ("xABC 5", "DEF 6", ("number",)),
        ("XML2", "XML3", ("code",)),
        ("ÉABC", "DEF", ()),
    ):
        require(conflicts(a, b) == conflicts(b, a) == expected, "Literal controls")


def summarize(raw, filtered, original):
    base = score.measure(raw)
    require(all(original[k] == v for k, v in base.items()), "Baseline changed")
    result = {}
    for mode in MODES:
        after = score.measure(filtered[mode])
        diff = score.contrast(filtered[mode], raw)
        require(
            not diff["gained"]
            and not diff["introduced"]
            and diff["avoided"] + diff["lost"] == base["accepted"] - after["accepted"],
            "Unexpected effect",
        )
        result[mode] = {
            "avoided": diff["avoided"],
            "lost": diff["lost"],
            "loss_delta": after["loss"] - base["loss"],
            "precision": after["precision"],
            "coverage": after["coverage"],
        }
    return result


def repeat(name, trial):
    ref = read(HERE / "results" / f"{name}.json")
    pin = read(trial.PLAN)
    receipt = read(trial.WORK / "seal")
    require(
        ref["protocol"] == pin["protocol"] == LOCK
        and receipt == ref["receipt"]
        and receipt["plan"] == digest(trial.PLAN)
        and all(digest(HERE / k) == v for k, v in pin["programs"].items()),
        "Reference mismatch",
    )
    sources, rows, cases = trial.inventory()
    require(sources == pin["sources"] and seal(cases) == pin["partition"], "Inventory")
    totals = defaultdict(lambda: defaultdict(list))
    for idx, (case, expected) in enumerate(zip(cases, receipt["files"], strict=True)):
        file = trial.WORK / f"{idx}.json"
        require(digest(file) == expected, "Predictions changed")
        row = read(file)
        app, _, view, a, b = case
        require(
            row["case"] == seal(case)
            and set(row["outputs"]) == set(pin["arms"]) | {"lexical"},
            "Case",
        )
        for arm, item in row["outputs"].items():
            links = item["links"]
            actions = {"base": score.actions(a, b, links)}
            reasons = [
                conflicts(rows[app][a[i]][0], rows[app][b[j]][1]) for i, j in links
            ]
            for mode in MODES:
                kept = [
                    pair
                    for pair, flags in zip(links, reasons, strict=True)
                    if not (flags if mode == "either" else mode in flags)
                ]
                actions[mode] = score.actions(a, b, kept)
            for key in (app, "pooled"):
                for mode, decisions in actions.items():
                    totals[key, view, arm][mode].extend(decisions)
    report = {}
    for (app, view, arm), observations in totals.items():
        report.setdefault(app, {}).setdefault(view, {})[arm] = summarize(
            observations["base"],
            observations,
            ref["results"][app][view]["methods"][arm],
        )
    return report


def run():
    verify()
    controls()
    require(read(PLAN) == plan(), "Study changed")
    data = {n: repeat(n, t) for n, t in COHORTS.items()}
    outcome = {}
    for app in dense_trial.APPS:
        flag = data["dense"][app]["partial"]["e5-small-centered"]["either"]
        outcome[app] = flag["avoided"] > 0 and flag["lost"] == 0
    return {
        "plan": digest(PLAN),
        "promotion": False,
        "endpoint": outcome,
        "results": data,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            plan() if sys.argv[1:] == ["plan"] else run(), indent=2, sort_keys=True
        )
    )
