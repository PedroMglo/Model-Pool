"""Evaluate shortlists separately from case-level review suggestions."""

import json
from collections import Counter

import banking_trial as trial
import paired
from check import digest, require
from squad_context import read


def hit(row, method, k):
    rank = row["positions"][method]
    return int(rank is not None and 1 <= rank <= k)


def outcome(row, method):
    value = row["labels"][method]
    return (
        "withheld"
        if value is None
        else "correct"
        if value == row["intent"]
        else "wrong"
    )


def utility(row, method):
    return {"correct": 0, "wrong": -10, "withheld": -1}[outcome(row, method)]


def decisions(rows, name):
    n = len(rows)
    states = Counter(outcome(r, name) for r in rows)
    accepted = n - states["withheld"]
    selected = [
        (r["intent"], int(r["labels"][name] == r["intent"]), 1)
        for r in rows
        if r["labels"][name] is not None
    ]
    return {
        "correct": states["correct"],
        "wrong": states["wrong"],
        "withheld": states["withheld"],
        "precision": states["correct"] / accepted if accepted else None,
        "precision_interval": paired.interval(selected),
        "represented_intents": len({k for k, _, _ in selected}),
        "coverage": accepted / n,
        "cost": {str(w): states["wrong"] * w + states["withheld"] for w in (1, 10, 50)},
    }


def summarize(rows):
    n = len(rows)
    require(
        n
        and len({r["id"] for r in rows}) == n
        and all(
            set(r["positions"]) == set(trial.METHODS)
            and set(r["labels"]) == set(trial.DECIDERS)
            for r in rows
        ),
        "Incomplete or duplicated proposals",
    )
    hits = {
        name: {
            str(k): sum(hit(r, name, k) for r in rows)
            for k in ((8,) if name == "reserved" else (1, 8, 16))
        }
        for name in trial.METHODS
    }
    gains = {
        control: paired.paired(
            [(r["intent"], hit(r, control, 8), hit(r, "reserved", 8)) for r in rows]
        )
        for control in trial.ARMS
    }
    proposals = {name: decisions(rows, name) for name in trial.DECIDERS}
    controls = [k + ".unanimous" for k in trial.NAMES] + [
        "reserved.unanimous",
        "consensus",
        "withhold",
    ]
    savings = {
        control: paired.paired(
            [(r["intent"], utility(r, control), utility(r, "cascade")) for r in rows]
        )
        for control in controls
    }
    for control, v in savings.items():
        require(
            v["delta"]
            == (proposals[control]["cost"]["10"] - proposals["cascade"]["cost"]["10"])
            / n,
            "Savings sign",
        )
    return {
        "n": n,
        "intents": len({r["intent"] for r in rows}),
        "hits": hits,
        "reserved_vs": gains,
        "replication_signal": all(
            gains[k]["interval"] and gains[k]["interval"][0] > 0
            for k in [trial.TEAM, *trial.NAMES]
        ),
        "decisions": proposals,
        "cascade_savings": savings,
        "cascade_reasons": Counter(r["reason"] for r in rows),
        "lists_consulted": Counter(str(r["steps"]) for r in rows),
        "cases_by_intent": sorted(Counter(r["intent"] for r in rows).values()),
    }


def score():
    observations, receipt = trial.observations(trial.verify())
    disjoint = [r for r in observations if not r["overlap"]]
    require(
        len(observations) - len(disjoint) == read(trial.build.PLAN)["overlap"],
        "Overlap",
    )
    full, clean = summarize(observations), summarize(disjoint)
    return {
        **receipt,
        "plan": digest(trial.PLAN),
        "full": full,
        "disjoint": clean,
        "replication_signal": full["replication_signal"]
        and clean["replication_signal"],
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
