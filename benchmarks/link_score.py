"""Evaluate the frozen conditional policy after all 18 cases have been sealed."""

from collections import Counter

import link_trial as trial
import orphan_score as original
from check import HERE, digest, require
from link_inventory import ROOT, TRACKS, inventory
from orphan_trial import read, save

from model_pool_mcp.qualification import seal


def evaluate(targets, count, proposals):
    require(
        len(targets) == 48
        and count in (36, 48)
        and all(t is None or type(t) is int and 0 <= t < count for t in targets),
        "Target range",
    )
    present = [t for t in targets if t is not None]
    require(
        len(present) == len(set(present)) and len(present) in (36, 48), "Unique labels"
    )
    links = {}
    for i, j in proposals:
        require(
            type(i) is int
            and type(j) is int
            and 0 <= i < 48
            and 0 <= j < count
            and i not in links
            and j not in links.values(),
            "Ambiguous or out-of-range link",
        )
        links[i] = j
    hits = {i for i, j in links.items() if targets[i] == j}
    errors = set(links) - hits
    return (
        links,
        hits,
        errors,
        {
            "queries": 48,
            "present": len(present),
            "accepted": len(links),
            "correct": len(hits),
            "wrong": len(errors),
            "wrong_on_missing": sum(targets[i] is None for i in errors),
            "review": 48 - len(links),
            "utility": len(hits) - 10 * len(errors),
        },
    )


def score_one(data, targets, count):
    arms = trial.ARMS
    require(
        set(data["runs"]) == set(arms) and set(data["links"]) == set(original.ALL),
        "Incomplete arms",
    )
    rows = {k: evaluate(targets, count, data["links"][k]) for k in arms}
    first, second, chosen = rows["embed_code"][0], rows["embed"][0], rows["adaptive"][0]
    full = {i: j for i, j in first.items() if second.get(i) == j}
    escalate = len(first) < trial.TRIGGER
    require(
        rows["consensus"][0] == full
        and chosen == (full if escalate else first)
        and escalate is ("embed" in data["runs"]["adaptive"]["encoders"]),
        "Branch or confirmation",
    )
    return {
        "elapsed": data["elapsed"],
        "runs": data["runs"],
        "conditional_first": data["conditional_first"],
        "escalated": escalate,
        "quality": {k: r[3] for k, r in rows.items()},
        "against": {
            k: original.difference(rows["adaptive"], rows[k]) for k in arms[:-1]
        },
    }


def summarize(rows):
    groups = list(rows.values())
    quality = {
        k: original.totals([r["quality"][k] for r in groups]) for k in trial.ARMS
    }
    comparisons = {}
    for name in trial.ARMS[:-1]:
        shifts = [
            g["quality"]["adaptive"]["utility"] - g["quality"][name]["utility"]
            for g in groups
        ]
        counter = Counter()
        for g in groups:
            counter.update(g["against"][name])
        comparisons[name] = {
            **counter,
            "utility_delta": sum(shifts),
            "sign": original.sign_test(shifts),
        }
    costs = {}
    for name in trial.ARMS:
        runs = [g["runs"][name] for g in groups]
        elapsed = sum(r["wall"] for r in runs)
        correct = quality[name]["correct"]
        parts = [b for run in runs for b in run["encoders"].values()]
        costs[name] = {
            "calls": sum(b["calls"] for b in parts),
            "seconds": elapsed,
            "ms_per_correct": 1000 * elapsed / correct if correct else None,
            "max_worker_or_server_kib": max(
                (b["peak_kib"] for b in parts), default=None
            ),
        }
    eligible = [
        k
        for k, g in rows.items()
        if (q := g["quality"]["adaptive"])["accepted"] >= 24
        and 100 * q["correct"] >= 98 * q["accepted"]
    ]
    return {
        "quality": quality,
        "against": comparisons,
        "cost": costs,
        "escalations": sum(g["escalated"] for g in groups),
        "within_thresholds": sorted(eligible),
    }


def score():
    lock = read(ROOT / "commit.json")
    pin = read(trial.PLAN)
    require(
        digest(trial.PLAN) == lock["plan"]
        and set(lock["files"]) == {k + "-" + t for k in pin["packages"] for t in TRACKS}
        and all(digest(ROOT / (k + ".json")) == v for k, v in lock["files"].items()),
        "Prediction seal",
    )
    manifest, tasks, key = inventory()
    require(
        pin == trial.plan(manifest, tasks, key) and pin["key_commitment"] == seal(key),
        "Input drift",
    )
    tracks = {}
    for track in TRACKS:
        groups = {
            name: score_one(
                read(ROOT / (name + "-" + track + ".json")),
                targets[track],
                len(tasks[name][1][track]),
            )
            for name, targets in key.items()
        }
        tracks[track] = {"groups": groups, "summary": summarize(groups)}
    save(
        trial.RESULT,
        {
            "adapter": digest(HERE / "link_score.py"),
            "lock": lock,
            "tracks": tracks,
            "promotion": False,
        },
    )


if __name__ == "__main__":
    score()
