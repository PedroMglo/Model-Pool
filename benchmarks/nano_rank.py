"""Audit identity and resource costs before evaluating NanoQuora on sealed ranks."""

import asyncio
import sys
import time
from collections import defaultdict
from unittest.mock import patch

import gaming_rank as pair
import math_rank as baseline
import nano_build as build
from check import HERE, digest, require
from faquad_score import times
from horizon_trial import save
from math_rank import event_counts
from nano_build import DATA, EVENTS, JOBS, NAMES, ROOT, WORK
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.grouped_index import unpack_batches
from examples.semantic_index import SemanticIndex
from model_pool_mcp.qualification import seal

PLAN = HERE / "nano-rank-plan.json"
RANKS = ROOT / "ranks.json"
STAMP = ROOT / "rank-seal"
FUSION = ROOT / "fusion-events"
RESULT = HERE / "results/nanoquora.json"


def plan():
    pin = pair.plan()
    pin["helpers"].update(
        {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/nano_rank.py",
                "benchmarks/nano_recount.py",
                "benchmarks/gaming_titles.py",
                "benchmarks/gaming_read.py",
                "examples/grouped_index.py",
            )
        }
    )
    pin.update(
        build=digest(build.PLAN),
        max_seconds=300,
        score_seconds=180,
        metrics=pin["metrics"].replace(
            "three previous communities", "all four previous communities"
        ),
        cost="Use every paired block, report first call separately and sum all wall times per provider and arm. Require equal steps, identical vectors, fewer loads and at least 20% aggregate response time reduction per provider, pay for all experiments. Includes preview, excludes CLI and ask controls from paired timings.",
    )
    return pin


def resource_stats(samples):
    return {
        **times(samples),
        "controls": sum(x["controls"] for x in samples),
        "steps": sum(x["steps"] for x in samples),
    }


def verify_costs(costs, groups):
    require(
        set(costs) == {"single", "grouped"}
        and len(costs["grouped"]) == 1
        and len(costs["single"]) == len(groups),
        "Incomplete costs",
    )
    for mode, calls in costs.items():
        required = [1] * len(groups) if mode == "single" else [len(groups)]
        require(
            [c["steps"] for c in calls] == required
            and all(
                c["loads"] == 1
                and c["controls"] in (0, 3)
                and 0 < c["peak"] <= 3500 * 1024
                and c["seconds"] > 0
                for c in calls
            )
            and sum(c["seconds"] for c in calls) <= 60,
            "Cost bounds",
        )


def audit_build(parts):
    stamp = read(WORK / "seal")
    require(
        stamp["plan"] == digest(build.PLAN)
        and digest(EVENTS) == stamp["events"]
        and 0 < stamp["seconds"] <= 1200
        and stamp["counts"] == event_counts(EVENTS, JOBS, 842, 14),
        "Build seal",
    )
    buckets = {k: {role: [] for role in parts} for k in NAMES}
    costs = defaultdict(list)
    first = []
    steady = []
    protocols = set()
    wins = dict.fromkeys(NAMES, 0)
    for i, (task, expected) in enumerate(
        zip(build.tasks(parts), stamp["hashes"], strict=True)
    ):
        name, role, _, groups, new_first = task
        row = checked(WORK / f"{i}.json", expected)
        result = row["result"]
        require(
            row["input"] == seal(task)
            and row["single"] == seal(result)
            and row["first"] is (i < JOBS)
            and result["role"] == role
            and len(result["vectors"]) == sum(map(len, groups))
            and "@" + build.bitext.PINS[name] + ":" in result["representation_id"],
            "Vector replay",
        )
        protocols.add(row["protocol"])
        # The input seal binds these boundaries. Both responses had to
        # preserve the same ordered vectors before a block could be sealed.
        buckets[name][role].extend(
            unpack_batches({**result, "batch_sizes": list(map(len, groups))})
        )
        verify_costs(row["costs"], groups)
        for mode in ["grouped", "single"] if new_first else ["single", "grouped"]:
            batch = row["costs"][mode]
            costs[name, mode].extend(batch)
            costs[name, mode, role].extend(batch)
            if row["first"] and mode == ("grouped" if new_first else "single"):
                first.append(batch[0])
                steady.extend(batch[1:])
            else:
                steady.extend(batch)
        wins[name] += row["costs"]["grouped"][0]["seconds"] < sum(
            c["seconds"] for c in row["costs"]["single"]
        )
    require(
        len(protocols) == 1 and len(first) == JOBS and len(steady) == 800 - JOBS,
        "Calls",
    )
    report = {}
    for name in NAMES:
        info = {
            mode: {
                **resource_stats(costs[name, mode]),
                "by_role": {k: resource_stats(costs[name, mode, k]) for k in parts},
            }
            for mode in ("grouped", "single")
        }
        a, b = info["single"], info["grouped"]
        require(
            a["steps"] == b["steps"] == a["loads"] == 320
            and b["loads"] == 80
            and a["controls"] == 12
            and b["controls"] == 9,
            "Calls per encoder",
        )
        report[name] = {
            **info,
            "faster_blocks": wins[name],
            "reduction": 1 - b["seconds"] / a["seconds"],
        }
    return buckets, {
        "build_seconds": stamp["seconds"],
        "events": stamp["counts"],
        "protocol": protocols.pop(),
        "first": times(first),
        "steady": times(steady),
        "by_model": report,
        "cost_signal": all(r["reduction"] >= 0.20 for r in report.values()),
    }


def retrieve(parts):
    buckets, stats = audit_build(parts)
    size = len(parts["passage"])
    start = time.monotonic()
    bm = FieldSearch(list(parts["passage"].values()))
    votes = {"bm25": [bm.search(q, limit=16) for q in parts["query"].values()]}
    costs = {"bm25": time.monotonic() - start}
    for name, groups in buckets.items():
        start = time.monotonic()
        index = SemanticIndex(groups["passage"], size=size)
        votes[name] = [
            x for queries in groups["query"] for x in index.search(queries, limit=16)
        ]
        costs[name] = time.monotonic() - start
    rows = [
        pair.shortlist(dict(zip(votes, ballots, strict=True)), size)
        for ballots in zip(*votes.values(), strict=True)
    ]
    require(len(rows) == len(parts["query"]), "Query count")
    return rows, stats, costs


def generate():
    start = time.monotonic()
    parts = build.inventory()
    require(
        not (DATA / "qrels").exists()
        and not FUSION.exists()
        and plan() == read(PLAN)
        and build.plan(parts) == read(build.PLAN),
        "Preflight",
    )
    rows, stats, costs = retrieve(parts)
    with (
        patch.multiple(
            baseline,
            PLAN=PLAN,
            EVENTS=FUSION,
            NAMES=pair.ENCODERS,
            TEAM=pair.ORDINARY,
            TARGET=pair.TARGET,
        ),
        patch.object(baseline.mcp, "audit", pair.audit_call),
    ):
        fusion = asyncio.run(baseline.fusion(parts, rows))
    elapsed = time.monotonic() - start
    require(
        elapsed <= plan()["max_seconds"]
        and plan() == read(PLAN)
        and not (DATA / "qrels").exists(),
        "Deadline or drift",
    )
    save(
        RANKS,
        {
            "plan": digest(PLAN),
            "vectors": digest(WORK / "seal"),
            "ranks": rows,
            "stats": stats,
            "fusion": fusion,
            "rank_seconds": elapsed,
            "search_seconds": costs,
        },
    )
    save(STAMP, {"sha256": digest(RANKS), "events": digest(FUSION)})


def audit():
    parts = build.inventory()
    require(plan() == read(PLAN) and build.plan(parts) == read(build.PLAN), "Plan")
    stamp = read(STAMP)
    result = checked(RANKS, stamp["sha256"])
    require(
        result["plan"] == digest(PLAN)
        and result["vectors"] == digest(WORK / "seal")
        and stamp["events"] == digest(FUSION)
        and result["fusion"]["events"] == event_counts(FUSION, 1, 0, 4),
        "Seals",
    )
    rows, stats, _ = retrieve(parts)
    require(rows == result.pop("ranks") and result["stats"] == stats, "Replay")
    return parts, rows, result


def overlap(parts):
    previous = pair.overlap(parts)

    def normalized(texts):
        return {" ".join(t.casefold().split()) for t in texts}

    queries = normalized(parts["query"].values())
    gaming = pair.trial.inventory()
    previous["gaming"] = {
        label: len(queries & normalized(gaming[key].values()))
        for key, label in (("query", "queries"), ("passage", "corpus"))
    }
    return previous


def score():
    start = time.monotonic()
    parts, rows, report = audit()
    previous = overlap(parts)
    docs = list(parts["passage"])
    selected = {
        q: {k: [docs[i] for i in v] for k, v in row.items()}
        for q, row in zip(parts["query"], rows, strict=True)
    }
    raw = build.load("labels")["qrels"]
    labels = defaultdict(set)
    for q, d in raw:
        require(
            q in selected and d in parts["passage"] and d not in labels[q], "Judgment"
        )
        labels[q].add(d)
    require(len(raw) == 70 and set(labels) == set(selected), "Missing links")
    report.update(pair.evaluate(selected, labels))
    require(
        time.monotonic() - start <= plan()["score_seconds"]
        and build.load("labels")["qrels"] == raw,
        "Drift",
    )
    return {
        **report,
        "overlap": previous,
        "rank_seal": digest(STAMP),
        "qrels": build.FILES["qrels"],
        "promotion": False,
        "scope": "All NanoQuora queries. Joint consumer and MCP retrieval. Human review, no automatic decision or generalization to full Quora. Charged common cost for all arms.",
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        require(not (DATA / "qrels").exists(), "Premature access")
        save(PLAN, plan())
    elif action == "run":
        generate()
    elif action == "audit":
        audit()
    elif action == "score":
        save(RESULT, score())
    elif action == "check":
        require(score() == read(RESULT), "Receipt changed")
    else:
        raise SystemExit("Expected pin, run, audit, score or check")
