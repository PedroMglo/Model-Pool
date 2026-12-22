"""Reconcile model calls first. Keep unlabelled sources out of point estimates."""

import json
from collections import Counter

import paired
import passage_score
import peer_passages_score as peer
import sciq_trial as study
from check import digest, require
from faquad_score import times
from sciq_trial import PLAN, WORK, A, B, read
from title_retrieval_score import bounds

from model_pool_mcp.qualification import seal


def verify_row(row, x, leader, pin):
    replies = row["replies"]
    stop, top = passage_score.reconcile(replies)
    actual = row["suggestions"]
    require(study.suggestions(replies, leader) == actual, "Consumer")
    adaptive = replies["adaptive"]
    peer.verify_observation(
        {
            "output": adaptive,
            "seconds": row["seconds"],
            "suggestions": {
                k: actual[k] for k in study.peer_passages.choices(adaptive)
            },
        },
        pin,
    )
    guesses = {k: v[0] if len(v) == 1 else None for k, v in top.items()}
    require(
        actual["preferred"] == guesses[A]
        and actual["confirmed"] == (leader if leader == guesses[A] else None)
        and actual["reviewer_confirmed"] == (leader if leader == guesses[B] else None)
        and actual["index"] == leader
        and actual["local"] == actual["preferred_lexical"]
        and actual["unique"] == guesses["adaptive"],
        "Decision",
    )
    checks = row["checks"]
    require(
        [r["transport"] for r in checks] == ["pt", "en", "cli"]
        and all(
            r["answer"] == adaptive["answer"] and r["loads"] == len(adaptive["models"])
            for r in checks
        ),
        "Parity",
    )
    streams = {**replies, **{v["transport"]: v for v in checks}}
    require(
        sum(r["seconds"] for r in streams.values()) <= row["seconds"]
        and all(
            0 < r["seconds"] <= pin["policy"]["max_seconds"]
            and 0 <= (r["peak"] or 0) <= pin["policy"]["max_mib"] * 1024
            for r in streams.values()
        ),
        "Resources",
    )
    return stop, streams, {**guesses, **actual}


def compare(rows):
    methods = peer.summarize(rows)
    candidate = methods["confirmed"]
    control = methods["local"]
    savings = {
        k: paired.paired(
            [
                (doc, peer.loss(r["confirmed"], 10), peer.loss(r[k], 10))
                for doc, r in rows
            ]
        )
        for k in ("local", "preferred_supported", "withhold", A, B, "index")
    }
    require(
        savings["local"]["delta"]
        == (control["cost"]["10"] - candidate["cost"]["10"]) / len(rows),
        "Sign",
    )
    return {
        "n": len(rows),
        "methods": methods,
        "savings": savings,
        "checks": {
            "coverage": candidate["coverage"] > control["coverage"],
            "precision": (candidate["precision"] or 0) >= 0.98,
            "loss": savings["local"]["interval"][0] > 0,
        },
    }


def score():
    stamp = read(WORK / "seal")
    pin = read(PLAN)
    items = study.tasks()
    require(pin == study.plan(items) and stamp["plan"] == digest(PLAN), "Plan drift")
    require(
        {p.name for p in WORK.glob("*.json")}
        == set(stamp["files"])
        == {f"{i:04}.json" for i in range(pin["n"])}
        and all(digest(WORK / p) == v for p, v in stamp["files"].items()),
        "Receipt drift",
    )
    labels = {seal(q): t for q, t in zip(*study.source(), strict=True)}
    known = []
    groups = {k: [] for k in ("absent", "present", "consensus", "escalated")}
    unknown = Counter()
    costs = {}
    cases = []
    for i, (key, x, leader) in enumerate(items):
        row = read(WORK / f"{i:04}.json")
        require(row["key"] == key and row["input"] == seal(x), "Inputs")
        stop, streams, guesses = verify_row(row, x, leader, pin)
        for k, r in streams.items():
            costs.setdefault(k, []).append(r)
        cases.append(row["seconds"])
        truth = labels[key]
        if not truth:
            unknown.update({k: int(v is not None) for k, v in guesses.items()})
            continue
        passages = x["passages"]
        gold = passages.index(truth) if truth in passages else None
        sample = seal(truth), {k: peer.decision(v, gold) for k, v in guesses.items()}
        known.append(sample)
        groups["consensus" if stop else "escalated"].append(sample)
        groups["absent" if gold is None else "present"].append(sample)
    require(
        len(known) == len({doc for doc, _ in known}) == pin["known"]
        and max(cases) + stamp["preparation"] <= pin["case_seconds"],
        "Population",
    )
    summary = compare(known)
    ranges = {}
    for name, r in summary["methods"].items():
        ranges[name] = bounds(
            Counter(
                confirmed=r["correct"],
                negative=r["wrong"],
                unknown=unknown[name],
                withheld=pin["n"] - r["correct"] - r["wrong"] - unknown[name],
            )
        )
    exclusive = Counter()
    for _, r in known:
        for name in (
            "adaptive",
            "full",
            "semantic_pair",
            "preferred_supported",
            "confirmed",
        ):
            right = r[name] == "correct"
            either = "correct" in (r[A], r[B])
            exclusive[f"{name}.only_team"] += int(right and not either)
            exclusive[f"{name}.lost_both"] += int(
                not right and r[A] == r[B] == "correct"
            )
    first = pin["jobs"]
    return {
        "plan": digest(PLAN),
        "receipts": digest(WORK / "seal"),
        "wall": stamp["wall"],
        "preparation": stamp["preparation"],
        "case_max": max(cases),
        "known": summary,
        "bounds": ranges,
        "exclusive": dict(exclusive),
        "groups": {
            k: {"n": len(rows), "methods": peer.summarize(rows) if rows else {}}
            for k, rows in groups.items()
        },
        "costs": {
            k: {"all": times(v), "first": times(v[:first]), "later": times(v[first:])}
            for k, v in costs.items()
        },
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
