"""Audit the sealed vector build, then rank every title before opening judgments."""

import hashlib
import json
import sys
import time
from itertools import combinations

import paired
import title_vectors as build
from check import HERE, digest, require
from cqa_score import clusters, judgments
from faquad_score import times
from horizon_trial import save
from squad_context import read

from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex, combine
from model_pool_mcp.qualification import seal

PLAN = HERE / "title-rank-plan.json"
ROOT = build.ROOT
RANKS = ROOT / "ranks.json"
NAMES = ["bm25", *build.NAMES]
ARMS = {
    "-".join(names): names
    for count in (1, 2, 3)
    for names in combinations(NAMES, count)
}
TEAM = "-".join(NAMES)


def plan():
    return {
        "build": digest(build.PLAN),
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/title_rank.py",
                "benchmarks/cqa_score.py",
                "benchmarks/paired.py",
                "benchmarks/faquad_score.py",
                "examples/field_search.py",
                "examples/passage_index.py",
                "examples/semantic_index.py",
            )
        },
        "arms": {k: list(v) for k, v in ARMS.items()},
        "primary": TEAM,
        "fusion": "Core fuse_rankings, 1/(60+rank) per nonempty provider. Break equal sums by best position then seal(ID). Return up to 16. Position from each list uses seal(ID) to break ties.",
        "cuts": [1, 8, 16],
        "max_seconds": 1200,
    }


def checked(path, expected):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Batch")
    return json.loads(raw)


def audit_build(parts):
    stamp = read(build.WORK / "seal")
    require(
        stamp["plan"] == digest(build.PLAN)
        and 0 < stamp["seconds"] <= build.SHARED_SECONDS,
        "Build",
    )
    buckets = {k: {"passage": [], "query": []} for k in build.NAMES}
    costs = {k: {"passage": [], "query": []} for k in build.NAMES}
    first, steady, protocols = [], [], set()
    for i, (task, expected) in enumerate(
        zip(build.batches(parts), stamp["hashes"], strict=True)
    ):
        name, role, _, _, edge = task
        path = build.WORK / f"{i}.json"
        row = checked(path, expected)
        require(
            row["input"] == seal(task)
            and row["calls"] == (4 if edge else 1)
            and row["first"] == (i < build.JOBS)
            and 0 < row["analyze_seconds"] <= build.POLICY["max_seconds"]
            and row["analyze_seconds"] <= row["seconds"]
            and 0 < row["peak"] <= build.POLICY["max_mib"] * 1024,
            "Usage",
        )
        protocols.add(row["protocol"])
        buckets[name][role].append((path, expected))
        sample = {"seconds": row["analyze_seconds"], "loads": 1, "peak": row["peak"]}
        (first if row["first"] else steady).append(sample)
        costs[name][role].append(
            {**sample, "total": row["seconds"], "calls": row["calls"]}
        )
    require(len(protocols) == 1, "Protocol")
    stats = {
        "build_seconds": stamp["seconds"],
        "protocol": protocols.pop(),
        "first": times(first),
        "steady": times(steady),
        "by_model": {
            name: {
                key: {
                    **times(rows),
                    "all_calls": sum(r["calls"] for r in rows),
                    "all_seconds": sum(r["total"] for r in rows),
                }
                for key, rows in groups.items()
            }
            for name, groups in costs.items()
        },
    }
    return buckets, stats


def generate(parts):
    before = time.monotonic()
    require(build.plan(parts) == read(build.PLAN), "Build environment")
    buckets, stats = audit_build(parts)
    n = len(parts["passage"])
    search_seconds = {}
    t = time.monotonic()
    lexical = FieldSearch(list(parts["passage"].values()))
    votes = {"bm25": [lexical.search(q, limit=16) for q in parts["query"].values()]}
    search_seconds["bm25"] = time.monotonic() - t
    for name, batches in buckets.items():
        t = time.monotonic()
        index = SemanticIndex(
            (checked(*p)["result"] for p in batches["passage"]), size=n
        )
        stats["by_model"][name]["representation"] = index.representation_id
        search_seconds[name + "-index"] = time.monotonic() - t
        t = time.monotonic()
        votes[name] = [
            row
            for p in batches["query"]
            for row in index.search(checked(*p)["result"], limit=16)
        ]
        search_seconds[name] = time.monotonic() - t
    t = time.monotonic()
    ranks = []
    for lists in zip(*votes.values(), strict=True):
        ballot = dict(zip(votes, lists, strict=True))
        ranks.append(
            {
                k: combine({m: ballot[m] for m in members}, size=n, limit=16)
                for k, members in ARMS.items()
            }
        )
    search_seconds["combine"] = time.monotonic() - t
    require(len(ranks) == len(parts["query"]), "Missing query")
    elapsed = time.monotonic() - before
    require(elapsed <= plan()["max_seconds"], "Ranking deadline")
    save(
        RANKS,
        {
            "plan": digest(PLAN),
            "vectors": digest(build.WORK / "seal"),
            "ranks": ranks,
            "ids": seal({k: list(v) for k, v in parts.items()}),
            "stats": stats,
            "rank_seconds": elapsed,
            "search_seconds": search_seconds,
        },
    )
    save(ROOT / "rank-seal", {"sha256": digest(RANKS)})


def evaluate(ranks, labels):
    groups = clusters(labels)
    n = len(labels)
    require(
        set(ranks) == set(labels) and all(set(x) == set(ARMS) for x in ranks.values()),
        "Missing ranks",
    )
    out = {
        "queries": n,
        "positives": sum(map(len, labels.values())),
        "units": len(set(groups.values())),
    }
    cuts = {}
    for cut in (1, 8, 16):
        hits = {
            m: {q for q, x in ranks.items() if labels[q].intersection(x[m][:cut])}
            for m in ARMS
        }
        pairs = {}
        if cut == 8:
            for name in ARMS:
                if name == TEAM:
                    continue
                pairs[name] = paired.paired(
                    [
                        (groups[q], int(q in hits[name]), int(q in hits[TEAM]))
                        for q in ranks
                    ]
                )
        union = set.union(*(hits[k] for k in NAMES))
        cuts[str(cut)] = {
            "hits": {k: len(v) for k, v in hits.items()},
            "exclusive": {
                k: len(hits[k].difference(*(hits[m] for m in NAMES if m != k)))
                for k in NAMES
            },
            "any_single": len(union),
            "team_only": len(hits[TEAM] - union),
            "lost_by_team": len(union - hits[TEAM]),
            "versus": pairs,
        }
    return {
        **out,
        "cuts": cuts,
        "replication_signal": all(
            cuts["8"]["versus"][m]["interval"][0] > 0 for m in NAMES
        ),
    }


def score(parts):
    result = checked(RANKS, read(ROOT / "rank-seal")["sha256"])
    require(
        result["plan"] == digest(PLAN)
        and result["vectors"] == digest(build.WORK / "seal")
        and result["ids"] == seal({k: list(v) for k, v in parts.items()})
        and build.plan(parts) == read(build.PLAN),
        "Identity",
    )
    docs = list(parts["passage"])
    ranks = {}
    for q, arms in zip(parts["query"], result["ranks"], strict=True):
        require(set(arms) == set(ARMS), "Arms")
        for key, row in arms.items():
            require(
                row
                == combine({m: arms[m] for m in ARMS[key]}, size=len(docs), limit=16)
                and (key == "bm25" or len(row) == 16),
                "Votes",
            )
        ranks[q] = {k: [docs[i] for i in row] for k, row in arms.items()}
    path = "qrels/android/test.tsv"
    require(digest(ROOT / path) == build.FILES[path], "Judgments")
    labels = judgments(ROOT / path, set(ranks), set(docs))
    summary = evaluate(ranks, labels)
    save(
        ROOT / "report.json",
        {
            **{k: v for k, v in result.items() if k not in ("ranks", "ids")},
            **summary,
            "rank_seal": digest(RANKS),
            "promotion": False,
        },
    )


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "pin":
        save(PLAN, plan())
    else:
        require(read(PLAN) == plan(), "Plan drift")
        {"rank": generate, "score": score}[action](build.inventory())
