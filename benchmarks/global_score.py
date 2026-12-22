"""Reconcile both global and local confirmations after the MCP trial seal."""

import json

import global_trial as study
import paired
import peer_passages_score as peer
import question_history
from check import HERE, digest, require
from faquad_score import times
from global_trial import ARMS, PLAN, WORK, read

from model_pool_mcp.qualification import seal


def verify_row(row, x, leader, pin):
    require(row["input"] == seal(x), "Input")
    choices = row["suggestions"]
    peers = {
        k: v for k, v in choices.items() if k not in ("index", "confirmed", "both")
    }
    peer.verify_observation({**row, "suggestions": peers}, pin)
    require(choices == study.choices(row["output"], leader), "Suggestion drift")
    votes = row["output"]["votes"]
    selected = peer.leaders(votes, [peer.A])
    lexical = peer.leaders(votes, [peer.LEX])
    agreed = leader if selected == [leader] else None
    require(
        choices["index"] == leader
        and choices["confirmed"] == agreed
        and choices["both"] == (agreed if lexical == selected else None),
        "Index votes",
    )
    return choices


def compare(samples):
    base = "words.preferred_lexical"
    candidate = "expanded.confirmed"
    methods = peer.summarize(samples)
    control, proposal = methods[base], methods[candidate]
    gain = paired.paired(
        [
            (doc, peer.loss(r[candidate], 10), peer.loss(r[base], 10))
            for doc, r in samples
        ]
    )
    return {
        "n": len(samples),
        "methods": methods,
        "gain": gain,
        "checks": {
            "precision": (proposal["precision"] or 0) >= 0.98,
            "coverage": proposal["coverage"] > control["coverage"],
            "loss": gain["interval"][0] > 0,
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
        == {f"{i:02}.json" for i in range(pin["n"])}
        and all(digest(WORK / p) == v for p, v in stamp["files"].items()),
        "Receipt drift",
    )
    audit = read(HERE / "results/question-history.json")
    fresh, history = question_history.history()["global"]
    require(history == audit["history"]["global"], "History drift")
    labels = study.select(labels=True)[1]
    samples = []
    clean = []
    times_by_arm = {k: [] for k in ARMS}
    groups = {k: {"absent": [], "present": []} for k in ARMS}
    retrieval = []
    cases = []
    for i, (k, arms) in enumerate(items):
        row = read(WORK / f"{i:02}.json")
        require(row["key"] == k and set(row["results"]) == set(ARMS), "Case")
        doc, reference = labels[k]
        methods = {}
        hits = []
        for arm in ARMS:
            x, leader = arms[arm]
            data = row["results"][arm]
            choices = verify_row(data, x, leader, pin)
            passages = x["passages"]
            found = reference in passages
            hits.append(int(found))
            gold = passages.index(reference) if found else None
            outcomes = {name: peer.decision(v, gold) for name, v in choices.items()}
            groups[arm]["present" if found else "absent"].append((doc, outcomes))
            methods.update({f"{arm}.{name}": r for name, r in outcomes.items()})
            times_by_arm[arm].append(data["output"])
        require(
            sum(r["seconds"] for r in row["results"].values())
            <= row["seconds"]
            <= pin["case_seconds"],
            "Case budget",
        )
        cases.append(row["seconds"])
        samples.append((doc, methods))
        if k in fresh:
            clean.append((doc, methods))
        retrieval.append((doc, *hits))
    require(
        len(clean) == len(fresh) and len({doc for doc, _ in samples}) == 48,
        "Population",
    )
    return {
        "plan": digest(PLAN),
        "receipts": digest(WORK / "seal"),
        "scorer": digest(HERE / "global_score.py"),
        "history": digest(HERE / "results/question-history.json"),
        "wall": stamp["wall"],
        "indexing": stamp["indexing"],
        "case_max": max(cases),
        "costs": {k: times(v) for k, v in times_by_arm.items()},
        "groups": {
            arm: {
                name: {"n": len(rows), "methods": peer.summarize(rows) if rows else {}}
                for name, rows in parts.items()
            }
            for arm, parts in groups.items()
        },
        "all": compare(samples),
        "fresh": compare(clean),
        "retrieval": paired.paired(retrieval),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
