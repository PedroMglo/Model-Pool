"""Transfer of protected review slots to a previously unused CQADupStack site."""

import asyncio
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from unittest.mock import patch

import cqa_trial
import math_titles as build
import minds_replay as mcp
import paired
import title_rank as reference
from check import HERE, call, digest, require, server
from cqa_score import clusters, judgments
from faquad_score import times
from horizon_trial import save
from math_titles import ROOT, WORK, base
from squad_context import read
from title_rank import ARMS, NAMES, TEAM, checked

from examples.field_search import FieldSearch
from examples.reserved_search import reserve
from examples.semantic_index import SemanticIndex, combine
from model_pool_mcp.qualification import seal

PLAN = HERE / "math-rank-plan.json"
RANKS = ROOT / "ranks.json"
STAMP = ROOT / "rank-seal"
EVENTS = ROOT / "fusion-events"
RESULT = HERE / "results/math-titles.json"
PROTECTED = {"reserved-" + k: v for k, v in ARMS.items() if len(v) > 1}
TARGET = "reserved-" + TEAM
PAIR = "reserved-" + "-".join(NAMES[:2])
ADAPTIVE = "agreement"
CONTROLS = [*NAMES, TEAM]


def plan():
    return {
        "build": digest(build.PLAN),
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/math_rank.py",
                "benchmarks/title_rank.py",
                "benchmarks/minds_replay.py",
                "benchmarks/cqa_score.py",
                "benchmarks/faquad_score.py",
                "benchmarks/paired.py",
                "benchmarks/cqa_read.py",
                "benchmarks/title_read.py",
                "examples/field_search.py",
                "examples/passage_index.py",
                "examples/semantic_index.py",
                "examples/reserved_search.py",
            )
        },
        "arms": {k: list(v) for k, v in {**ARMS, **PROTECTED, ADAPTIVE: NAMES}.items()},
        "primary": TARGET,
        "controls": CONTROLS,
        "fusion_policy": mcp.POLICY,
        "prompts": mcp.PROMPTS,
        "max_seconds": 1200,
        "score_seconds": 300,
        "protocol": "Interleave protected and ordinary triple alternating first method per query. MCP preview and analyze each, CLI and PT/EN ask on first and last. Require exact agreement with local reference including order, scope and evidence. No model in fusion.",
        "metrics": "Paired differences candidate minus each other arm. Cluster bootstrap on shared positives. Any single at eight is an oracle union, never a method. Report exact casefolded whitespace overlap with earlier sites, keep all queries. Adaptive stopping requires identical complete top-eight sets for BM25 and E5.",
    }


def early_stop(row):
    a, b = (row[k][:8] for k in NAMES[:2])
    return len(set(a)) == 8 and set(a) == set(b)


def shortlist(ballot, size):
    require(set(ballot) == set(NAMES), "Incomplete ballot")
    rows = {}
    for arms, method, limit in ((ARMS, combine, 16), (PROTECTED, reserve, 8)):
        for name, members in arms.items():
            rows[name] = method({m: ballot[m] for m in members}, size=size, limit=limit)
    rows[ADAPTIVE] = rows[PAIR if early_stop(rows) else TARGET]
    return rows


def event_counts(path, servers, workers, cli):
    counts = Counter(path.read_text().splitlines())
    expected = {"started": servers + workers + cli, "server": servers, "cli": cli}
    if workers:
        expected["worker"] = workers
    require(dict(counts) == expected, "Unexpected process or network activity")
    return dict(counts)


def retrieve(parts):
    stamp = read(WORK / "seal")
    require(digest(build.EVENTS) == stamp["events"], "Events")
    with patch.multiple(base, WORK=WORK, PLAN=build.PLAN):
        buckets, stats = reference.audit_build(parts)
    stats["events"] = event_counts(
        build.EVENTS, base.JOBS, len(stamp["hashes"]) + 24, 8
    )
    size = len(parts["passage"])
    costs = {}
    start = time.monotonic()
    lexical = FieldSearch(list(parts["passage"].values()))
    votes = {"bm25": [lexical.search(q, limit=16) for q in parts["query"].values()]}
    costs["bm25"] = time.monotonic() - start
    for name, batches in buckets.items():
        start = time.monotonic()
        index = SemanticIndex(
            (checked(*p)["result"] for p in batches["passage"]), size=size
        )
        stats["by_model"][name]["representation"] = index.representation_id
        costs[name + "-index"] = time.monotonic() - start
        start = time.monotonic()
        votes[name] = [
            r
            for p in batches["query"]
            for r in index.search(checked(*p)["result"], limit=16)
        ]
        costs[name] = time.monotonic() - start
    start = time.monotonic()
    rows = [
        shortlist(dict(zip(votes, lists, strict=True)), size)
        for lists in zip(*votes.values(), strict=True)
    ]
    require(len(rows) == len(parts["query"]), "Query count")
    costs["local"] = time.monotonic() - start
    return rows, stats, costs


def requests(parts, rows):
    corpus = seal(list(parts["passage"]))
    for i, (query, row) in enumerate(zip(parts["query"], rows, strict=True)):
        scope = seal([digest(PLAN), corpus, query])
        for method in [TEAM, TARGET] if i % 2 else [TARGET, TEAM]:
            spec = {
                "size": len(parts["passage"]),
                "limit": 8,
                "reserve": method == TARGET,
                "lists": [{"scope": scope, "positions": row[k]} for k in NAMES],
            }
            req = {
                "language": "en",
                "capabilities": ["rerank"],
                "policy": mcp.POLICY,
                "inputs": {"retrieval_mode": "rank_fusion", "rank_fusion": spec},
            }
            yield method, req, row[method][:8], i in (0, len(rows) - 1)


async def fusion(parts, rows):
    samples = {TEAM: [], TARGET: []}
    receipts = []
    controls = 0
    with build.observe(EVENTS):
        async with server() as (session, version):
            desc = (await call(session, "capabilities", {}))["contracts"]["rerank"]
            require("rank_fusion" in desc["retrieval_mode"], "Discovery")
            for name, req, expected, edge in requests(parts, rows):
                t = time.monotonic()
                preview = await call(session, "preview", {"request": req})
                require(
                    preview["status"] == "preview"
                    and preview["planning"]["steps"] == ["rerank"]
                    and preview["execution"]["models_loaded"]
                    == preview["execution"]["steps_used"]
                    == 0,
                    "Preview",
                )
                out = await call(session, "analyze", {"request": req})
                elapsed = time.monotonic() - t
                result = mcp.audit(out, req, expected)
                receipts.append(seal([req, result]))
                samples[name].append(
                    {
                        "seconds": elapsed,
                        "peak": out["execution"]["peak_tree_rss_kib"],
                        "loads": 0,
                    }
                )
                if edge:
                    for prompt in [*mcp.PROMPTS, None]:
                        reply = (
                            await call(
                                session,
                                "ask",
                                {
                                    "instruction": prompt,
                                    "inputs": req["inputs"],
                                    "policy": mcp.POLICY,
                                    "presentation": "diagnostic",
                                },
                            )
                            if prompt
                            else await asyncio.to_thread(mcp.cli, req)
                        )
                        require(mcp.audit(reply, req, expected) == result, "Endpoint")
                        controls += 1
                require(time.monotonic() - t <= 60, "Fusion timeout")
    require(len(receipts) == 2 * len(rows) and controls == 12, "Calls")
    return {
        "protocol": version,
        "calls": len(receipts),
        "controls": controls,
        "sealed": seal(receipts),
        "events": event_counts(EVENTS, 1, 0, 4),
        "times": {k: times(v) for k, v in samples.items()},
    }


def generate():
    before = time.monotonic()
    parts = build.inventory()
    require(
        not (ROOT / "qrels").exists()
        and not EVENTS.exists()
        and plan() == read(PLAN)
        and build.plan(parts) == read(build.PLAN),
        "Preflight",
    )
    rows, stats, costs = retrieve(parts)
    remote = asyncio.run(fusion(parts, rows))
    require(plan() == read(PLAN) and not (ROOT / "qrels").exists(), "Drift")
    elapsed = time.monotonic() - before
    require(elapsed <= plan()["max_seconds"], "Timeout")
    save(
        RANKS,
        {
            "plan": digest(PLAN),
            "vectors": digest(WORK / "seal"),
            "ranks": rows,
            "stats": stats,
            "fusion": remote,
            "rank_seconds": elapsed,
            "search_seconds": costs,
        },
    )
    save(STAMP, {"sha256": digest(RANKS), "events": digest(EVENTS)})


def overlap(parts):
    def normalized(texts):
        return {seal(" ".join(t.casefold().split())) for t in texts}

    queries = normalized(parts["query"].values())
    output = {
        "unique": len(queries),
        "same_site_title": len(queries & normalized(parts["passage"].values())),
    }
    for name, reader, source in (
        ("android", "title_read.py", base),
        ("english", "cqa_read.py", cqa_trial),
    ):
        require(
            all(
                digest(source.ROOT / k) == v
                for k, v in source.FILES.items()
                if k.startswith("corpus/")
            ),
            "Previous inputs",
        )
        previous = json.loads(
            subprocess.check_output(
                [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / reader], timeout=60
            )
        )
        output[name] = {
            k: len(queries & normalized(text for _, text in previous[k]))
            for k in ("queries", "corpus")
        }
    return output


def evaluate(rows, labels):
    require(
        set(rows) == set(labels)
        and all(
            set(row) == set(ARMS) | set(PROTECTED) | {ADAPTIVE} for row in rows.values()
        ),
        "Incomplete lists",
    )
    groups = clusters(labels)
    require(len(set(groups.values())) > 1, "Need independent units")
    ordinary = reference.evaluate(
        {q: {k: x[k] for k in ARMS} for q, x in rows.items()}, labels
    )
    hits = {
        m: {q for q, x in rows.items() if labels[q].intersection(x[m][:8])}
        for m in [*ARMS, *PROTECTED, ADAPTIVE]
    }
    union = set.union(*(hits[k] for k in NAMES))
    pairs = {
        name: paired.paired(
            [(groups[q], int(q in hit), int(q in hits[TARGET])) for q in rows]
        )
        for name, hit in hits.items()
        if name != TARGET
    }
    return {
        "queries": len(rows),
        "units": ordinary["units"],
        "positives": ordinary["positives"],
        "ordinary": ordinary["cuts"],
        "hits": {k: len(v) for k, v in hits.items()},
        "team_only": len(hits[TARGET] - union),
        "lost_by_team": len(union - hits[TARGET]),
        "any_single": len(union),
        "versus": pairs,
        "changed_membership": sum(
            set(x[TARGET]) != set(x[TEAM][:8]) for x in rows.values()
        ),
        "early_stops": sum(early_stop(x) for x in rows.values()),
        "signal": all(pairs[k]["interval"][0] > 0 for k in CONTROLS),
    }


def audit():
    parts = build.inventory()
    require(plan() == read(PLAN) and build.plan(parts) == read(build.PLAN), "Plan")
    stamp = read(STAMP)
    result = checked(RANKS, stamp["sha256"])
    require(
        result["plan"] == digest(PLAN)
        and result["vectors"] == digest(WORK / "seal")
        and stamp["events"] == digest(EVENTS)
        and result["fusion"]["events"] == event_counts(EVENTS, 1, 0, 4),
        "Seals",
    )
    rows, stats, _ = retrieve(parts)
    require(rows == result.pop("ranks") and result["stats"] == stats, "Replay")
    return parts, rows, result


def score():
    start = time.monotonic()
    parts, rows, result = audit()
    previous = overlap(parts)
    documents = list(parts["passage"])
    selected = {
        q: {k: [documents[i] for i in v] for k, v in row.items()}
        for q, row in zip(parts["query"], rows, strict=True)
    }
    spec = read(build.PLAN)["judgments"]
    path = ROOT / "qrels" / spec["path"]
    raw = path.read_bytes()
    blob = hashlib.sha1(
        b"blob %d\0" % len(raw) + raw, usedforsecurity=False
    ).hexdigest()
    require(len(raw) == spec["bytes"] and blob == spec["blob"], "Judgments")
    labels = judgments(path, set(selected), set(documents))
    report = evaluate(selected, labels)
    require(
        path.read_bytes() == raw
        and time.monotonic() - start <= plan()["score_seconds"],
        "Scoring budget or drift",
    )
    return {
        **result,
        **report,
        "overlap": previous,
        "rank_seal": digest(STAMP),
        "qrels": digest(path),
        "promotion": False,
        "scope": "Joint human-review retrieval diagnostic, all shared costs included. No automatic decision. Same benchmark family as Android and English. Query batch timings are not single-request latency.",
    }


if __name__ == "__main__":
    action = sys.argv[1:]
    if action == ["pin"]:
        require(not (ROOT / "qrels").exists(), "Premature access")
        save(PLAN, plan())
    elif action == ["run"]:
        generate()
    elif action == ["audit"]:
        audit()
    elif action == ["score"]:
        save(RESULT, score())
    elif action == ["check"]:
        require(score() == read(RESULT), "Receipt changed")
    else:
        raise SystemExit("Expected pin, run, audit, score or check")
