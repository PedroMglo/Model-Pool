"""Reconcile source-level decisions and costs only after predictions are sealed."""

import json
import math
from pathlib import Path
from statistics import median

import paired
import peer_passages as trial
from check import digest, require
from passage_score import LEX, A, B, leaders
from peer_passages import PLAN, WORK

from model_pool_mcp.qualification import seal

BASE = "preferred_lexical"
CANDIDATE = "preferred_supported"


def verify_observation(obs, pin):
    row = obs["output"]
    votes = row["votes"]
    require(len(votes) == 8 and all(A in v for v in votes), "Incomplete primary")
    lexical = leaders(votes, [LEX])
    primary = leaders(votes, [A])
    stopped = len(primary) == 1 and lexical == primary
    expected = [A] if stopped else [A, B]
    preview = row["preview"]
    require(
        row["status"] == "ok"
        and not row["code"]
        and row["models"] == expected
        and row["skipped"] == ({B: "consensus"} if stopped else {})
        and row["steps"] == len(expected) + 1
        and row["steps"] <= pin["policy"]["max_steps"]
        and all(set(expected) <= set(v) <= set(expected + [LEX]) for v in votes)
        and sorted(row["top"]) == leaders(votes, [*expected, LEX])
        and preview["encoder_order"] == [A, B]
        and preview["may_stop_on_consensus"] == (len(lexical) == 1)
        and preview["native"] == ("bm25" if lexical else "none")
        and not preview["skipped"]
        and not preview["insufficient_evidence"],
        "Route drift",
    )
    require(
        0 < row["seconds"] <= pin["policy"]["max_seconds"]
        and row["seconds"] <= obs["seconds"] <= pin["case_seconds"]
        and 0 < row["peak"] <= pin["policy"]["max_mib"] * 1024,
        "Resource limits",
    )
    actual = obs["suggestions"]
    require(actual == trial.choices(row), "Consumer drift")
    confirm = primary[0] if stopped else None
    second = leaders(votes, [B])
    extra = not stopped and len(primary) == 1 and primary == second
    require(
        actual["preferred"] == (primary[0] if len(primary) == 1 else None)
        and actual[BASE] == confirm
        and actual[CANDIDATE] == (primary[0] if extra else confirm),
        "Corroboration drift",
    )
    return stopped


def decision(guess, truth):
    return "withheld" if guess is None else "correct" if guess == truth else "wrong"


def loss(outcome, weight):
    return weight if outcome == "wrong" else int(outcome == "withheld")


def summarize(samples):
    n = len(samples)
    stats = {}
    for name in samples[0][1]:
        responses = [s[name] for _, s in samples]
        good = responses.count("correct")
        bad = responses.count("wrong")
        accepted = good + bad
        stats[name] = {
            "correct": good,
            "wrong": bad,
            "withheld": n - accepted,
            "precision": good / accepted if accepted else None,
            "coverage": accepted / n,
            "cost": {str(w): sum(loss(r, w) for r in responses) for w in (1, 10, 50)},
        }
    return stats


def measure(lang, tasks, pin, stamp):
    groups = {"consensus": [], "escalated": []}
    seconds = []
    total = []
    peak = 0
    samples = []
    for i, (key, inputs, gold) in enumerate(tasks):
        path = WORK / f"{lang}-{i:03}.json"
        require(digest(path) == stamp["files"][path.name], "Chunk drift")
        obs = json.loads(path.read_text())
        require(obs["key"] == key and obs["input"] == seal(inputs), "Task drift")
        stopped = verify_observation(obs, pin)
        seconds.append(obs["output"]["seconds"])
        total.append(obs["seconds"])
        peak = max(peak, obs["output"]["peak"])
        sample = (key, {k: decision(v, gold) for k, v in obs["suggestions"].items()})
        samples.append(sample)
        groups["consensus" if stopped else "escalated"].append(sample)
    stats = summarize(samples)
    base, candidate = stats[BASE], stats[CANDIDATE]
    differences = paired.paired(
        [(k, loss(s[CANDIDATE], 10), loss(s[BASE], 10)) for k, s in samples]
    )
    return {
        "n": len(samples),
        "partition": seal([k for k, _ in samples]),
        "methods": stats,
        "routes": {
            k: {"n": len(v), "methods": summarize(v) if v else {}}
            for k, v in groups.items()
        },
        "saved_cost_per_query": differences,
        "checks": {
            "coverage": candidate["coverage"] > base["coverage"],
            "precision": (candidate["precision"] or 0) >= 0.98,
            "cost": candidate["cost"]["10"] < base["cost"]["10"],
        },
        "cost": {
            "loads": len(samples) + len(groups["escalated"]),
            "seconds": math.fsum(seconds),
            "p50": median(seconds),
            "p95": sorted(seconds)[math.ceil(0.95 * len(seconds)) - 1],
            "max": max(seconds),
            "peak_kib": peak,
            "case_max": max(total),
        },
    }


def score():
    stamp = json.loads((WORK / "seal").read_text())
    pin = json.loads(PLAN.read_text())
    require(pin == trial.plan() and stamp["plan"] == digest(PLAN), "Plan drift")
    require(
        set(stamp["files"])
        == {f"{lang}-{i:03}.json" for lang in trial.LANG for i in range(pin["pairs"])},
        "Coverage",
    )
    results = {
        lang: measure(lang, items, pin, stamp) for lang, items in trial.tasks().items()
    }
    return {
        "plan": digest(PLAN),
        "seal": digest(WORK / "seal"),
        "wall": stamp["wall"],
        "scorer": digest(Path(__file__)),
        "results": results,
        "met_both": all(all(r["checks"].values()) for r in results.values()),
        "promotion": False,
        "scope": "Two translations of the same questions. Shared analysis per question. Positive cost delta favours peer confirmation. Intervals resample links, ignoring shared distractors.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
