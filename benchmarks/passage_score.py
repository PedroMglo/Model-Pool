"""Verify sealed passage votes and compare actual calls with fixed rank replays."""

import json
import math
from pathlib import Path
from statistics import median

import paired
import passage_trial as trial
from check import HERE, digest, require
from passage_trial import PLAN, WORK, A, B

from model_pool_mcp.qualification import seal

LEX = "bm25"
REPLAYS = {A: [A], B: [B], "semantic_pair": [A, B], "full": [LEX, A, B]}


def leaders(votes, members):
    """Reconstruct equal-weight reciprocal ranks independently of the engine."""
    scores = [
        math.fsum(1 / (60 + row[k]) for k in members if k in row) for row in votes
    ]
    best = max(scores, default=0)
    if not best:
        return []
    return [i for i, s in enumerate(scores) if math.isclose(s, best, rel_tol=1e-12)]


def reconcile(replies):
    require(replies.keys() == trial.ARMS.keys(), "Incomplete controls")
    all_votes = [{} for _ in range(8)]
    for arm in ("primary", "secondary"):
        for i, row in enumerate(replies[arm]["votes"]):
            for name, rank in row.items():
                require(
                    1 <= rank <= 8 and all_votes[i].setdefault(name, rank) == rank,
                    "Vote drift",
                )
    names = {k for r in all_votes for k in r}
    require(
        {A, B} <= names <= {A, B, LEX} and all(A in r and B in r for r in all_votes),
        "Incomplete controls",
    )
    lex = leaders(all_votes, [LEX])
    stop = len(lex) == 1 and lex == leaders(all_votes, [A])
    expected = {
        "native": [],
        "primary": [A],
        "secondary": [B],
        "adaptive": [A] if stop else [A, B],
    }
    results = {}
    for arm, row in replies.items():
        members = [LEX, *expected[arm]]
        preview = row["preview"]
        allowed = [A, B] if arm == "adaptive" else expected[arm]
        top = leaders(all_votes, members)
        require(
            preview["encoder_order"] == allowed
            and preview["native"] == ("bm25" if lex else "none")
            and preview["may_stop_on_consensus"]
            == (arm == "adaptive" and len(lex) == 1)
            and preview["insufficient_evidence"] == (arm == "native" and not lex)
            and row["models"] == expected[arm]
            and row["steps"] == len(expected[arm]) + 1
            and row["status"] == ("ok" if top else "abstain")
            and row["code"] == (None if top else "insufficient_evidence")
            and sorted(row["top"]) == top,
            "Route or rank drift",
        )
        if arm == "adaptive":
            require(
                row["skipped"] == ({B: "consensus"} if stop else {}), "Stopping rule"
            )
        require(
            row["votes"]
            == (
                [{k: v for k, v in r.items() if k in members} for r in all_votes]
                if top
                else []
            ),
            "Control mismatch",
        )
        results[arm] = top
    results.update({k: leaders(all_votes, v) for k, v in REPLAYS.items()})
    return stop, results


def summarize(samples, pin):
    groups = {}
    for key, gold, replies in samples:
        stop, top = reconcile(replies)
        groups[key] = (stop, {k: (int(v == [gold]), len(v)) for k, v in top.items()})
    n = len(samples)
    require(n == len(groups) == pin["pairs"], "Groups")
    methods = {}
    for name in (*trial.ARMS, *REPLAYS):
        hits = sum(m[name][0] for _, m in groups.values())
        unique = sum(m[name][1] == 1 for _, m in groups.values())
        ties = sum(m[name][1] > 1 for _, m in groups.values())
        row = {
            "hits": hits,
            "unique": unique,
            "ties": ties,
            "empty": n - unique - ties,
            "recall_at_one": hits / n,
            "precision": hits / unique if unique else None,
            "coverage": unique / n,
        }
        if name in trial.ARMS:
            data = [r[name] for _, _, r in samples]
            seconds = sorted(x["seconds"] for x in data)
            peak = max(x["peak"] or 0 for x in data)
            require(
                0 < seconds[0] <= seconds[-1] <= pin["policy"]["max_seconds"]
                and peak <= pin["policy"]["max_mib"] * 1024,
                "Resource limits",
            )
            row["cost"] = {
                "seconds": math.fsum(seconds),
                "p50": median(seconds),
                "p95": seconds[math.ceil(0.95 * n) - 1],
                "max": seconds[-1],
                "peak_kib": peak,
                "loads": sum(len(x["models"]) for x in data),
                "steps": sum(x["steps"] for x in data),
            }
        methods[name] = row
    comparisons = {}
    for name in methods:
        if name == "adaptive":
            continue
        by_group = [(k, m[name][0], m["adaptive"][0]) for k, (_, m) in groups.items()]
        comparisons[name] = {
            **paired.paired(by_group),
            "both_wrong": sum(a == b == 0 for _, a, b in by_group),
            "both_correct": sum(a == b == 1 for _, a, b in by_group),
        }
    by_stop = {}
    for choice, section in ((True, "consensus"), (False, "escalated")):
        subset = [m for stop, m in groups.values() if stop == choice]
        by_stop[section] = {
            "n": len(subset),
            "hits": {k: sum(m[k][0] for m in subset) for k in methods},
        }
    return {
        "n": n,
        "partition": seal([k for k, _, _ in samples]),
        "methods": methods,
        "adaptive_vs": comparisons,
        "routes": by_stop,
    }


def score():
    stamp = json.loads((WORK / "seal").read_text())
    pin = json.loads(PLAN.read_text())
    require(stamp["plan"] == digest(PLAN) and pin == trial.plan(), "Study drift")
    require(
        set(stamp["files"])
        == {f"{lang}-{i:02}.json" for lang in trial.LANG for i in range(pin["pairs"])},
        "Receipt",
    )
    results = {}
    for lang in trial.LANG:
        samples = []
        durations = []
        for i, (key, inputs, gold) in enumerate(trial.cases(lang)):
            path = WORK / f"{lang}-{i:02}.json"
            require(digest(path) == stamp["files"][path.name], "Chunk drift")
            obs = json.loads(path.read_text())
            require(
                obs["key"] == key
                and obs["input"] == seal(inputs)
                and sum(r["seconds"] for r in obs["replies"].values())
                <= obs["seconds"]
                <= pin["case_seconds"],
                "Case drift",
            )
            durations.append(obs["seconds"])
            samples.append((key, gold, obs["replies"]))
        results[lang] = {**summarize(samples, pin), "case_max": max(durations)}
    return {
        "scorer": digest(Path(__file__)),
        "paired": digest(HERE / "paired.py"),
        "plan": digest(PLAN),
        "seal": digest(WORK / "seal"),
        "wall": stamp["wall"],
        "results": results,
        "replays": REPLAYS,
        "promotion": False,
        "scope": "Two language views of the same links. Direct methods include BM25 where positive. Other rankings replay individual votes. Measured memory is worker-tree peak, absent for native calls. Bootstrap intervals descriptive only.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
