"""Run one E5-only and one collaborative HINT3 search before opening answers."""

import asyncio
import sys
import time
from pathlib import Path

import hint_vectors as build
import minds_replay as replay
from check import HERE, call, digest, require, server
from entity_validation import cli
from horizon_trial import save
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex, combine
from examples.sparse_vote import SparseVote
from model_pool_mcp import rank_fusion
from model_pool_mcp.qualification import seal

PLAN = HERE / "hint-plan.json"
FILE = build.ROOT / "proposals.json"
STAMP = build.ROOT / "proposal-seal"
PRIMARY = "pair.unanimous"
CONTROLS = ["e5.unanimous", "bm25.unanimous"]
METHODS = [
    f"{key}.{method}"
    for key in ("e5", "bm25", "pair")
    for method in ("majority", "unanimous")
] + ["sparse", "withhold"]


def plan():
    require(Path(rank_fusion.__file__).is_relative_to(Path(sys.prefix)), "Installed")
    return {
        "build": digest(build.PLAN),
        "arms": {a: digest(build.ROOT / a / "seal") for a in build.ARMS},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "hint_trial.py",
                "hint_score.py",
                "minds_trial.py",
                "banking_score.py",
                "minds_replay.py",
                "paired.py",
                "../examples/example_vote.py",
                "../examples/sparse_vote.py",
                "../examples/field_search.py",
                "../examples/passage_index.py",
                "../examples/semantic_index.py",
            )
        },
        "implementation": digest(Path(rank_fusion.__file__)),
        "primary": PRIMARY,
        "controls": CONTROLS,
        "deciders": METHODS,
        "policy": replay.POLICY,
        "prompts": replay.PROMPTS,
        "retrieval": "Top 16 stable positions per provider. MCP rank_fusion without reservation returns eight. Compare to local reference, audit all ranks and evidence. PT, EN and CLI on first and last query per service. Compare E5 ranks across independent builds.",
        "voting": "First eight distinct uncontested texts required for majority (>4) or unanimity. Sparse secondary requires both leading prefixes of length min(8, uncontested distinct examples in class), minimum three, to be distinct, uncontested and unanimous for the same label. No minimum-score tuning.",
        "evaluation": "Exact trimmed labels, unseen means unsupported. Report case-only differences separately. Both full and casefold whitespace disjoint views. Pair savings by true intent, 2000 cluster bootstrap samples. True positive costs 0, abstention on supported costs 1, all errors cost 1, 10 or 50. Require build primary on each service and view. No training or actions.",
    }


def verify():
    parts = build.inventory()
    require(
        build.plan(parts) == read(build.PLAN) and plan() == read(PLAN), "Plan drift"
    )
    return parts


def vote(voter, name, ranking):
    majority, unanimous = voter.ballot(ranking[:8])
    return {name + ".majority": majority, name + ".unanimous": unanimous}


def propose(voter, dense, lexical, pair):
    return {
        **vote(voter, "e5", dense),
        **vote(voter, "bm25", lexical),
        **vote(voter, "pair", pair),
        "sparse": voter.agreement(dense[:8], lexical[:8]),
        "withhold": None,
    }


async def fuse(session, size, scope, lexical, dense, edge):
    start = time.monotonic()
    expected = combine({"bm25": lexical, "e5": dense}, size=size, limit=8)
    spec = {
        "lists": [{"positions": v, "scope": scope} for v in (lexical, dense)],
        "size": size,
        "reserve": False,
        "limit": 8,
    }
    inputs = {"retrieval_mode": "rank_fusion", "rank_fusion": spec}
    req = {
        "language": "en",
        "policy": replay.POLICY,
        "capabilities": ["rerank"],
        "inputs": inputs,
    }
    preview = await call(session, "preview", {"request": req})
    require(
        preview["status"] == "preview"
        and preview["planning"]["steps"] == ["rerank"]
        and preview["execution"]["steps_used"]
        == preview["execution"]["models_loaded"]
        == 0,
        "Preview",
    )
    response = await call(session, "analyze", {"request": req})
    result = replay.audit(response, req, expected)
    if edge:
        for prompt in [*replay.PROMPTS, None]:
            reply = (
                await call(
                    session,
                    "ask",
                    {
                        "instruction": prompt,
                        "inputs": inputs,
                        "policy": replay.POLICY,
                        "presentation": "diagnostic",
                    },
                )
                if prompt
                else await asyncio.to_thread(cli, req)
            )
            require(replay.audit(reply, req, expected) == result, "Endpoint")
    require(time.monotonic() - start <= 60, "Fusion timeout")
    return [v["index"] for v in result["ranking"]], seal([req, result])


def voter_for(service, part):
    labels = build.column(service, "passage", "label")
    return SparseVote(
        list(part["passage"].values()), [labels[i] for i in part["passage"]]
    )


def audit(parts, arm):
    buckets, stats = build.audit(parts, arm)
    require(stats["build_seconds"] <= 1800, "Budget")
    pending = {k: iter(v) for k, v in buckets[build.MODEL].items()}
    packs = {}
    stats["service_batch_seconds"] = {}
    for service, part in parts.items():
        packs[service] = {
            r: [next(pending[r]) for _ in range(0, len(ids), 16)]
            for r, ids in part.items()
        }
        stats["service_batch_seconds"][service] = sum(
            checked(*p)["seconds"] for v in packs[service].values() for p in v
        )
    require(all(next(it, None) is None for it in pending.values()), "Extra batches")
    return packs, stats


async def search(parts, packs, session=None):
    results = {}
    timing = {}
    for service, part in parts.items():
        t = time.monotonic()
        docs = part["passage"]
        voter = voter_for(service, part)
        key = seal([service, list(docs)])
        batch = packs[service]
        index = SemanticIndex(
            (checked(*p)["result"] for p in batch["passage"]), size=len(docs)
        )
        dense = [
            ranking
            for p in batch["query"]
            for ranking in index.search(checked(*p)["result"], limit=16)
        ]
        lexical = FieldSearch(list(docs.values())) if session else None
        rows = {}
        for i, (query, ranking) in enumerate(zip(part["query"], dense, strict=True)):
            if session:
                lex = lexical.search(part["query"][query], limit=16)
                pair, trace = await fuse(
                    session,
                    len(docs),
                    seal([key, query]),
                    lex,
                    ranking,
                    i in (0, len(dense) - 1),
                )
                rows[query] = {
                    "dense": ranking,
                    "lex": lex,
                    "pair": pair,
                    "trace": trace,
                    "labels": propose(voter, ranking, lex, pair),
                }
            else:
                rows[query] = {"dense": ranking, "labels": vote(voter, "e5", ranking)}
        results[service] = rows
        timing[service] = time.monotonic() - t
    return results, timing


async def run():
    parts = verify()
    data = {"plan": digest(PLAN), "stats": {}, "results": {}}
    for arm in build.ARMS:
        packs, stats = audit(parts, arm)
        start = time.monotonic()
        if arm == "single":
            rows, timing = await search(parts, packs)
        else:
            async with server() as (session, version):
                require(version == stats["protocol"], "Transport")
                rows, timing = await search(parts, packs, session)
        seconds = time.monotonic() - start
        require(seconds <= 600, "Search budget")
        data["stats"][arm] = {**stats, "seconds": seconds, "search_seconds": timing}
        data["results"][arm] = rows
    verify()
    save(FILE, data)
    save(STAMP, {"plan": digest(PLAN), "file": digest(FILE)})


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit("Expected pin or run")
