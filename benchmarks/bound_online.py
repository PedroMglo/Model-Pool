"""Interleaved independent requests against a read-only HINT3 catalogue."""

import asyncio
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import bitext
import bound_check as gate
import hint_trial as trial
import hint_vectors as source
import title_vectors
from check import HERE, call, digest, require, server
from horizon_trial import save
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex, combine
from examples.unanimous_review import UnanimousReview
from model_pool_mcp.qualification import seal

PLAN = HERE / "bound-online-plan.json"
ROOT = gate.ROOT / "online"
SERVICE = "sofmattress"
JOBS = 5
ARMS = ["full", "bounded"]
N = 397


def inputs():
    parts = source.inventory()
    previous = read(HERE / "results/hint.json")
    require(
        digest(trial.PLAN) == previous["plan"]
        and digest(source.PLAN) == read(trial.PLAN)["build"]
        and read(trial.PLAN)["arms"]["team"] == digest(source.ROOT / "team/seal")
        and digest(trial.FILE) == previous["file"],
        "Index identity",
    )
    batches = trial.audit(parts, "team")[0][SERVICE]["passage"]
    config = {
        **gate.pin(["bound_online.py"], True),
        "service": SERVICE,
        "source": digest(HERE / "results/hint.json"),
        "catalogue": [v for _, v in batches],
        "inputs": seal(parts[SERVICE]),
        "jobs": JOBS,
        "arms": ARMS,
        "cases": N,
        "embed_policy": title_vectors.POLICY,
        "embed_prompts": title_vectors.PROMPTS,
        "case_seconds": 240,
        "total_seconds": 1200,
        "scope": "Post hoc cost and equivalence on all 397 original Sofmattress queries. Frozen HINT3 team passage batches only. New independent BM25 and E5 rankings in both paths. No labels except those of examples. No transfer or promotion claim.",
        "design": "Five lanes, same installed package. Alternate which arm goes first per query. Full always embeds. Bounded first calls preview and analyze on anonymous lexical groups, withholds if proved impossible, otherwise embeds and fuses. Check PT/EN ask and CLI at endpoints outside primary cost. One E5 query per call. No retry. Include ranking, audit and transport in service time. Exclude indexing and startup. Worker peak excludes consumer and MCP parent.",
        "criterion": "Zero proposal changes or false skips vs current full, compare all against prior team. Count skipped embeddings, total service time, cold first query per lane, p50 and p95, worker peak and per-query savings. Require fewer actual loads and lower total service time. Report tails even if worse.",
    }
    return config, parts[SERVICE], batches


def catalogue(part):
    labels = source.column(SERVICE, "passage", "label")
    docs = list(part["passage"].values())
    return UnanimousReview(docs, [labels[i] for i in part["passage"]]), FieldSearch(
        docs
    )


async def query(session, home, voter, lexical, index, arm, i, text, key):
    start = time.monotonic()
    lex = lexical.search(text, limit=16)
    skip, bound = False, None
    if arm == "bounded":
        skip, bound = await gate.check(session, voter, lex, key)
    dense, pair, trace, proposal, peak = [], [], None, None, 0
    if not skip:
        response = await title_vectors.encode(
            session, (gate.MODEL, "query", i, [text], False), home
        )
        peak = response["peak"]
        (dense,) = index.search(response["result"], limit=16)
        pair, trace = await trial.fuse(session, len(voter.keys), key, lex, dense, False)
        proposal = voter.ballot(pair)[1]
    return {
        "seconds": time.monotonic() - start,
        "lex": lex,
        "bound": bound,
        "dense": dense,
        "pair": pair,
        "proposal": proposal,
        "trace": trace,
        "peak": peak,
    }


async def lane(items, part, batches):
    voter, lexical = catalogue(part)
    index = SemanticIndex(
        (checked(*p)["result"] for p in batches), size=len(voter.keys)
    )
    scope = seal(list(part["passage"].items()))
    with (
        bitext.store([gate.MODEL]) as home,
        patch.object(title_vectors, "NAMES", [gate.MODEL]),
    ):
        async with server() as (session, _):
            caps = (await call(session, "capabilities", {}))["contracts"]
            require({"rerank", "embed"} <= caps.keys(), "Discovery")
            for i, uid in items:
                text = part["query"][uid]
                key = seal([scope, uid, text])
                clock = time.monotonic()
                results = {}
                for arm in ARMS[:: 1 if i % 2 == 0 else -1]:
                    results[arm] = await query(
                        session, home, voter, lexical, index, arm, i, text, key
                    )
                if i in (0, N - 1):
                    full = results["full"]
                    await gate.check(session, voter, full["lex"], key, True)
                    parity = await title_vectors.encode(
                        session, (gate.MODEL, "query", i, [text], True), home
                    )
                    require(
                        index.search(parity["result"], limit=16) == [full["dense"]],
                        "Embedding parity",
                    )
                    require(
                        (
                            await trial.fuse(
                                session,
                                len(voter.keys),
                                key,
                                full["lex"],
                                full["dense"],
                                True,
                            )
                        )[0]
                        == full["pair"],
                        "Fusion parity",
                    )
                elapsed = time.monotonic() - clock
                save(
                    ROOT / f"{i}.json",
                    {"key": key, "results": results, "seconds": elapsed},
                )
                require(elapsed <= 240, "Case time")


def worker(args):
    asyncio.run(lane(*args))


def run():
    config, part, batches = inputs()
    require(config == read(PLAN), "Plan")
    items = list(enumerate(part["query"]))
    require(len(items) == N, "Cases")
    ROOT.mkdir(mode=0o700)
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(worker, [(items[i::JOBS], part, batches) for i in range(JOBS)]))
    elapsed = time.monotonic() - start
    require(elapsed <= 1200 and inputs()[0] == config, "Time or drift")
    save(
        ROOT / "seal",
        {
            "plan": digest(PLAN),
            "seconds": elapsed,
            "hashes": [digest(ROOT / f"{i}.json") for i in range(N)],
        },
    )


def durations(rows):
    costs = sorted(r["seconds"] * 1000 for r in rows)
    return {
        "n": len(rows),
        "p50_ms": costs[math.ceil(0.5 * len(rows)) - 1],
        "p95_ms": costs[math.ceil(0.95 * len(rows)) - 1],
        "total_ms": sum(costs),
        "peak_worker_kib": max(r["peak"] for r in rows),
        "loads": sum(bool(r["dense"]) for r in rows),
    }


def report():
    config, part, _ = inputs()
    stamp = read(ROOT / "seal")
    require(
        config == read(PLAN)
        and stamp["plan"] == digest(PLAN)
        and 0 < stamp["seconds"] <= 1200
        and len(stamp["hashes"]) == N,
        "Seal",
    )
    voter, lexical = catalogue(part)
    previous = read(trial.FILE)["results"]["team"][SERVICE]
    scope = seal(list(part["passage"].items()))
    arms = {arm: [] for arm in ARMS}
    changes = prior = unsafe = 0
    for i, uid in enumerate(part["query"]):
        text = part["query"][uid]
        row = checked(ROOT / f"{i}.json", stamp["hashes"][i])
        require(
            row["key"] == seal([scope, uid, text]) and 0 < row["seconds"] <= 240, "Case"
        )
        lex = lexical.search(text, limit=16)
        expected = gate.reference([voter.labels[j] for j in lex], len(voter.keys))
        for arm in ARMS:
            r = row["results"][arm]
            require(0 < r["seconds"] <= 120 and r["lex"] == lex, "Timing")
            if arm == "bounded":
                require(
                    r["bound"]["bound"] == expected
                    and len(r["bound"]["trace"]) == 64
                    and 0 < r["bound"]["seconds"] <= r["seconds"],
                    "Gate",
                )
            else:
                require(r["bound"] is None, "Control")
            if arm == "bounded" and expected < 8:
                require(
                    not r["dense"]
                    and not r["pair"]
                    and r["proposal"] is None
                    and r["trace"] is None
                    and r["peak"] == 0,
                    "Skip",
                )
            else:
                fusion = combine(
                    {"lex": lex, "e5": r["dense"]}, size=len(voter.keys), limit=8
                )
                require(
                    len(r["dense"]) == 16
                    and r["pair"] == fusion
                    and r["proposal"] == voter.ballot(fusion)[1]
                    and 0 < r["peak"] <= 3500 * 1024
                    and len(r["trace"]) == 64,
                    "Fusion",
                )
            arms[arm].append(r)
        a, b = arms["full"][-1], arms["bounded"][-1]
        changes += a["proposal"] != b["proposal"]
        unsafe += expected < 8 and a["proposal"] is not None
        prior += a["proposal"] != previous[uid]["labels"]["pair.unanimous"]
    costs = {
        k: {
            "all": durations(v),
            "first": durations(v[:JOBS]),
            "steady": durations(v[JOBS:]),
            "proposals": sum(r["proposal"] is not None for r in v),
        }
        for k, v in arms.items()
    }
    saved = {
        k: costs["full"]["all"][k] - costs["bounded"]["all"][k]
        for k in ("loads", "total_ms")
    }
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "costs": costs,
        "saved": saved,
        "wall_seconds": stamp["seconds"],
        "changes": changes,
        "false_skips": unsafe,
        "previous_changes": prior,
        "passed": not (changes or unsafe or prior) and min(saved.values()) > 0,
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, inputs()[0])
    elif sys.argv[1:] == ["--run"]:
        run()
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
