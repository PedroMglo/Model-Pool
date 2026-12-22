"""Verify direct article requests and measure whether an annotated span is covered."""

import json
import math
from collections import Counter
from statistics import median

import article_cap as study
import paired
from article_cap import ARMS, PLAN, ROOT
from check import digest, require
from squad_context import read
from squad_context_score import covers

from model_pool_mcp.qualification import seal


def assess(row, arm, ref, expected, pin):
    obs = row["output"]
    chunks, eligible, leader = expected
    checks = row["checks"]
    count = len(eligible) if arm == "eight" else len(chunks)
    loads = int(arm != "words" and leader is not None and count >= 2)
    require(
        set(checks)
        == ({"analyze", "pt", "en", "cli"} if arm == "eight" else {"analyze"})
        and all(
            r["receipt"] == seal(obs)
            and 0 < r["seconds"] <= pin["policy"]["max_seconds"]
            and 0 <= r["peak"] <= pin["policy"]["max_mib"] * 1024
            for r in checks.values()
        ),
        "Parity",
    )
    require(
        obs["encoded"] == count * loads
        and obs["loads"] == loads
        and obs["steps"] == 1 + loads
        and obs["candidates"] == len(chunks),
        "Accounting",
    )
    accepted = obs["reason"] == "accepted"
    require(
        (
            accepted
            and obs["status"] == "ok"
            and len(obs["first"]) == 1
            and obs["first"][0][0] == leader
            and len(obs["context"]) == 3
        )
        or (
            not accepted
            and not obs["first"]
            and not obs["context"]
            and (obs["status"] == "abstain" or obs["reason"] == "lexical_tie")
        ),
        "Outcome",
    )
    for idx, line, lo, hi in obs["first"] + obs["context"]:
        p = chunks[idx]
        require(
            p["line"] == line and p["column"] == lo + 1 and hi - lo == len(p["text"]),
            "Source coordinate",
        )
    return {
        "accepted": int(accepted),
        "first": int(covers(obs["first"], *ref)),
        "context": int(covers(obs["context"], *ref)),
        **{k: obs[k] for k in ("reason", "loads", "steps", "encoded", "candidates")},
        "seconds": checks["analyze"]["seconds"],
        "peak": checks["analyze"]["peak"],
    }


def summarize(data):
    n = len(data)
    totals = {
        k: sum(r[k] for r in data)
        for k in (
            "accepted",
            "first",
            "context",
            "loads",
            "steps",
            "encoded",
            "candidates",
        )
    }
    accepted = totals["accepted"]
    times = sorted(r["seconds"] for r in data)
    return {
        **totals,
        "n": n,
        "wrong": accepted - totals["first"],
        "coverage": accepted / n,
        "precision": totals["first"] / accepted if accepted else None,
        "context_precision": totals["context"] / accepted if accepted else None,
        "reasons": dict(Counter(r["reason"] for r in data)),
        "seconds": math.fsum(times),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * n) - 1],
        "peak_kib": max(r["peak"] for r in data),
    }


def score():
    pin = read(PLAN)
    stamp = read(ROOT / "seal")
    require(study.plan() == pin and stamp["plan"] == digest(PLAN), "Plan drift")
    require(
        {p.name for p in ROOT.glob("*.json")}
        == set(stamp["files"])
        == {f"{i:02}.json" for i in range(pin["n"])}
        and all(digest(ROOT / p) == v for p, v in stamp["files"].items()),
        "Receipt drift",
    )
    answers = dict(study.selected(labels=True))
    cases = []
    durations = []
    for i, (key, (query, lines)) in enumerate(study.selected()):
        row = read(ROOT / f"{i:02}.json")
        require(
            row["input"] == seal([key, query, lines])
            and row["revoked"]
            and set(row["arms"]) == set(ARMS)
            and sum(
                c["seconds"] for a in row["arms"].values() for c in a["checks"].values()
            )
            <= row["seconds"]
            <= pin["case_seconds"],
            "Case",
        )
        expected = study.expectation(query, lines)
        cases.append(
            (
                key,
                {
                    arm: assess(row["arms"][arm], arm, answers[key], expected, pin)
                    for arm in ARMS
                },
            )
        )
        durations.append(row["seconds"])
    methods = {k: summarize([r[k] for _, r in cases]) for k in ARMS}
    diff = {
        metric: paired.paired(
            [(k, r["all"][metric], r["eight"][metric]) for k, r in cases]
        )
        for metric in ("first", "context", "accepted")
    }
    candidate, control = methods["eight"], methods["all"]
    return {
        "plan": digest(PLAN),
        "receipts": digest(ROOT / "seal"),
        "methods": methods,
        "paired": diff,
        "checks": {
            "no_lost_hits": diff["first"]["worse"] == 0,
            "no_extra_errors": candidate["wrong"] <= control["wrong"],
            "precision": (candidate["precision"] or 0) >= 0.98,
            "fewer_candidates": candidate["encoded"] < control["encoded"],
            "lower_time": candidate["seconds"] < control["seconds"],
        },
        "wall": stamp["wall"],
        "case_max": max(durations),
        "parity": len(cases),
        "revoked": len(cases),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
