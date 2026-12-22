"""Reconcile the sealed FaQuAD passage receipts before looking up gold contexts."""

import json
import math
from statistics import median

import faquad as study
import paired
import passage_score
import peer_passages_score as peer
from check import HERE, digest, require
from faquad import PLAN, WORK

from model_pool_mcp.qualification import seal


def labels():
    return {
        seal(q["id"]): (seal(doc["title"]), par["context"].strip())
        for doc in study.read("dev")
        for par in doc["paragraphs"]
        for q in par["qas"]
    }


def outcomes(top, suggestions, truth):
    # A missing source has no valid index. An abstention still costs one.
    votes = {k: v[0] if len(v) == 1 else None for k, v in top.items()}
    require(
        votes["adaptive"] == suggestions["unique"]
        and votes[study.trial.A] == suggestions["preferred"],
        "Leader drift",
    )
    combined = {
        **votes,
        **{k: v for k, v in suggestions.items() if k not in ("unique", "preferred")},
    }
    return {k: peer.decision(v, truth) for k, v in combined.items()}


def times(rows):
    elapsed = sorted(r["seconds"] for r in rows)
    return {
        "seconds": math.fsum(elapsed),
        "p50": median(elapsed),
        "p95": elapsed[math.ceil(0.95 * len(rows)) - 1],
        "max": elapsed[-1],
        "peak_kib": max(r["peak"] or 0 for r in rows),
        "loads": sum(r["loads"] if "loads" in r else len(r["models"]) for r in rows),
    }


def measure(samples):
    require(samples, "Empty trial")
    methods = peer.summarize(samples)
    base, candidate = methods[peer.BASE], methods[peer.CANDIDATE]
    return {
        "n": len(samples),
        "methods": methods,
        "saved_cost_per_query": paired.paired(
            [
                (doc, peer.loss(row[peer.CANDIDATE], 10), peer.loss(row[peer.BASE], 10))
                for doc, row in samples
            ]
        ),
        "checks": {
            "precision": (candidate["precision"] or 0) >= 0.98,
            "coverage": candidate["coverage"] > base["coverage"],
            "cost": candidate["cost"]["10"] < base["cost"]["10"],
        },
    }


def score():
    stamp = json.loads((WORK / "seal").read_text())
    pin = json.loads(PLAN.read_text())
    require(stamp["plan"] == digest(PLAN) and pin == study.plan(), "Plan drift")
    expected = {f"{i:02}.json" for i in range(pin["n"])}
    require(
        {p.name for p in WORK.glob("*.json")} == set(stamp["files"]) == expected
        and all(digest(WORK / p) == v for p, v in stamp["files"].items()),
        "Receipt drift",
    )
    truth = labels()
    samples = []
    groups = {"present": [], "absent": [], "consensus": [], "escalated": []}
    streams = {k: [] for k in (*pin["arms"], "pt", "en", "cli")}
    cases = []
    for i, (key, inputs) in enumerate(study.tasks()):
        row = json.loads((WORK / f"{i:02}.json").read_text())
        require(row["key"] == key and row["input"] == seal(inputs), "Input drift")
        replies = row["replies"]
        stopped, top = passage_score.reconcile(replies)
        adaptive = replies["adaptive"]
        check = {
            "output": adaptive,
            "seconds": row["seconds"],
            "suggestions": row["suggestions"],
        }
        require(stopped == peer.verify_observation(check, pin), "Consensus drift")
        for name, reply in replies.items():
            streams[name].append(reply)
        require(
            [r["transport"] for r in row["checks"]] == ["pt", "en", "cli"],
            "Missing parity",
        )
        for check in row["checks"]:
            require(
                check["answer"] == adaptive["answer"]
                and check["loads"] == len(adaptive["models"]),
                "Parity drift",
            )
            streams[check["transport"]].append(check)
        cases.append(row["seconds"])
        doc, reference = truth[key]
        options = inputs["passages"]
        gold = options.index(reference) if reference in options else None
        sample = doc, outcomes(top, row["suggestions"], gold)
        samples.append(sample)
        groups["consensus" if stopped else "escalated"].append(sample)
        groups["present" if gold is not None else "absent"].append(sample)
    costs = {k: times(v) for k, v in streams.items()}
    require(
        len(truth) == len(samples) == pin["n"]
        and max(cases) <= pin["case_seconds"]
        and all(
            0 < r["seconds"] <= pin["policy"]["max_seconds"]
            and 0 <= (r["peak"] or 0) <= 1024 * pin["policy"]["max_mib"]
            for series in streams.values()
            for r in series
        ),
        "Limits",
    )
    return {
        "plan": digest(PLAN),
        "scorer": digest(HERE / "faquad_score.py"),
        "receipts": digest(WORK / "seal"),
        "parity": {k: len(streams[k]) for k in ("pt", "en", "cli")},
        "engine_costs": costs,
        "case_max": max(cases),
        "wall": stamp["wall"],
        "all": measure(samples),
        "groups": {k: measure(v) if v else {"n": 0} for k, v in groups.items()},
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
