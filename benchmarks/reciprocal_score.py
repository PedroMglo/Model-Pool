"""Audit one-to-one proposals and contrast actions against the frozen references."""

import json
from collections import Counter, defaultdict

import reciprocal_trial as trial
from check import HERE, LOCK, digest, require
from squad_context import read

from model_pool_mcp.qualification import seal

TEAM = "team-best"
SINGLES = (
    "raw-e5",
    "raw-mini",
    "e5-small-best",
    "e5-small-cost",
    "paraphrase-minilm-best",
    "paraphrase-minilm-cost",
)


def actions(left, right, edges):
    require(
        len(set(left)) == len(left) and len(set(right)) == len(right),
        "Duplicate reference",
    )
    choices = {}
    taken = set()
    for i, j in edges:
        require(
            type(i) is int
            and type(j) is int
            and 0 <= i < len(left)
            and 0 <= j < len(right)
            and i not in choices
            and j not in taken,
            "Invalid link",
        )
        choices[i] = right[j]
        taken.add(j)
    candidates = set(right)
    return [
        "ok"
        if choices.get(i) == k
        else ("error" if k in candidates else "absent_error")
        if i in choices
        else ("skip" if k in candidates else "absent")
        for i, k in enumerate(left)
    ]


def measure(values):
    freq = Counter(values)
    good = freq["ok"]
    wrong = freq["error"] + freq["absent_error"]
    n = len(values)
    accepted = good + wrong
    return {
        "sources": n,
        "available": good + freq["error"] + freq["skip"],
        "accepted": accepted,
        "correct": good,
        "wrong": wrong,
        "on_missing": freq["absent_error"],
        "skipped": freq["skip"],
        "precision": good / accepted if accepted else None,
        "coverage": accepted / n,
        "loss": 10 * wrong + freq["skip"],
    }


def contrast(a, b):
    pairs = list(zip(a, b, strict=True))
    return {
        "gained": sum(x == "ok" and y != "ok" for x, y in pairs),
        "lost": sum(x != "ok" and y == "ok" for x, y in pairs),
        "introduced": sum(
            x.endswith("error") and not y.endswith("error") for x, y in pairs
        ),
        "avoided": sum(
            not x.endswith("error") and y.endswith("error") for x, y in pairs
        ),
    }


def assess(methods):
    return {
        "methods": {k: measure(v) for k, v in methods.items()},
        "team_vs": {
            k: contrast(methods[TEAM], v) for k, v in methods.items() if k != TEAM
        },
        "team_only_correct": sum(
            v == "ok" and all(methods[m][i] != "ok" for m in SINGLES)
            for i, v in enumerate(methods[TEAM])
        ),
    }


def blockers(views):
    failed = []
    for view in ("partial", "complete"):
        m = views[view]["methods"]
        r = m[TEAM]
        if not r["accepted"] or 50 * r["wrong"] > r["accepted"]:
            failed.append(view + "_precision")
        if 2 * r["accepted"] < r["sources"]:
            failed.append(view + "_coverage")
        if view == "partial":
            for k in (*SINGLES, "lexical", "defer"):
                if r["loss"] >= m[k]["loss"]:
                    failed.append("loss_vs_" + k)
    if views["disjoint"]["methods"][TEAM]["accepted"]:
        failed.append("disjoint")
    return failed


def report():
    pin = read(trial.PLAN)
    receipt = read(trial.RECEIPT)
    require(
        pin == trial.plan()
        and receipt["plan"] == digest(trial.PLAN)
        and receipt["predictions"] == digest(trial.PREDICTIONS),
        "Modified inputs",
    )
    preds = read(trial.PREDICTIONS)
    _, rows = trial.build.inventory()
    groups = list(trial.groups(rows))
    require(seal(groups) == pin["partition"], "Partition")
    data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for name, i, view, left, right in groups:
        outputs = preds["cases"].pop(f"{name}/{i}/{view}")
        require(
            set(outputs) == set(pin["arms"]) | set(pin["controls"])
            and len(left) == len(right) == 80
            and len(set(left) & set(right)) == pin["views"][view],
            "Incomplete case",
        )
        for arm, links in outputs.items():
            decisions = actions(left, right, links)
            for key in (name, "pooled"):
                data[key][view][arm].extend(decisions)
    require(not preds["cases"], "Extra cases")
    results = {
        name: {view: assess(m) for view, m in views.items()}
        for name, views in data.items()
    }
    return {
        "protocol": LOCK,
        "plan": digest(trial.PLAN),
        "scorer": digest(HERE / "reciprocal_score.py"),
        "receipt": receipt,
        "index": preds["index"],
        "blockers": {k: blockers(results[k]) for k in trial.build.APPS},
        "results": results,
        "scope": "Paired consumer replay. Four views of each source, no pooling across views for qualification. Team-only successes compare against six single variants. Links are unique per block. No independent verifier for individual decisions. No native promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
