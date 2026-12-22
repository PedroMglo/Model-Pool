"""Online cost of one request at a time against the frozen Sofmattress index."""

import asyncio
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import hint_trial as trial
import hint_vectors as build
import minds_replay
import title_vectors
from check import HERE, call, digest, require, server
from delivery import tree
from horizon_trial import save
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex
from model_pool_mcp.qualification import seal

SERVICE = "sofmattress"
PLAN = HERE / "hint-online-plan.json"
ROOT = build.ROOT / "online"
JOBS = 5


def inputs():
    parts = build.inventory()
    facts = build.plan(parts)
    before = read(build.PLAN)
    require(
        {**facts, "engine": before["engine"]} == before
        and trial.plan() == read(trial.PLAN),
        "Index inputs",
    )
    path = HERE / "results/delivery-hint.json"
    import model_pool_mcp

    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix))
        and tree(package) == read(path)["package"],
        "Installed package",
    )
    packs, _ = trial.audit(parts, "team")
    part = parts[SERVICE]
    batches = packs[SERVICE]["passage"]
    config = {
        "supersedes": digest(HERE / "hint-latency-plan.json"),
        "correction": "Initial run stopped before saving rows. Native fusion reports zero worker RSS. Retain the raw value, record consumer and server high-water marks separately. No end-to-end memory qualification.",
        "delivery": digest(path),
        "engine": facts["engine"],
        "hardware": facts["hardware"],
        "model": facts["model"],
        "trial": digest(trial.PLAN),
        "source": digest(HERE / "results/hint.json"),
        "adapter": digest(Path(__file__)),
        "service": SERVICE,
        "jobs": JOBS,
        "requests": len(part["query"]),
        "ordering": seal(list(part["query"])),
        "passages": [d for _, d in batches],
        "seconds": 900,
        "query_seconds": 120,
        "policy": title_vectors.POLICY,
        "fusion_policy": minds_replay.POLICY,
        "design": "Post hoc diagnostic. Smallest full HINT3 set. Five concurrent warm sessions, fixed corpus index from earlier team build. Every query embedded separately. Full E5 prefix charged to both paths. Time BM25 plus MCP fusion, audit and unanimous vote as alternative suffix. Measure worker tree peak for each request. No CLI edge controls or repeated prompts inside timing. No timing threshold tuned to results.",
        "analysis": "Only after sealing, split times by supported versus unsupported. Report nearest-rank p50 and p95 including cold queries. Compare E5 and pair at error price 10 with observed 98% precision and coverage floors 1 and 30 percent. Check latency caps 1000, 3000 and 60000 ms. No quality qualification. Compare predictions to historical batch run.",
    }
    return config, part, batches


def high_water(pid):
    lines = Path(f"/proc/{pid}/status").read_text().splitlines()
    return int(next(v for v in lines if v.startswith("VmHWM:")).split()[1])


async def run_lane(items, part, batches):
    voter = trial.voter_for(SERVICE, part)
    size = len(voter.keys)
    index = SemanticIndex((checked(*p)["result"] for p in batches), size=size)
    lexical = FieldSearch(list(part["passage"].values()))
    key = seal([SERVICE, list(part["passage"])])
    with (
        bitext.store([build.MODEL]) as home,
        patch.object(title_vectors, "NAMES", [build.MODEL]),
    ):
        async with server() as (session, version):
            (pid,) = Path(f"/proc/self/task/{os.getpid()}/children").read_text().split()
            for i, query in items:
                text = part["query"][query]
                start = time.monotonic()
                response = await title_vectors.encode(
                    session, (build.MODEL, "query", i, [text], False), home
                )
                (dense,) = index.search(response["result"], limit=16)
                split = time.monotonic()
                single = voter.ballot(dense[:8])[1]
                end = time.monotonic()
                lex = lexical.search(text, limit=16)
                fusion_peak = []

                async def observed(*args, fusion_peak=fusion_peak):
                    reply = await call(*args)
                    if args[1] == "analyze":
                        fusion_peak.append(reply["execution"]["peak_tree_rss_kib"])
                    return reply

                with patch.object(trial, "call", observed):
                    pair, trace = await trial.fuse(
                        session, size, seal([key, query]), lex, dense, False
                    )
                joint = voter.ballot(pair)[1]
                finish = time.monotonic()
                (peak,) = fusion_peak
                require(
                    0 <= peak <= minds_replay.POLICY["max_mib"] * 1024
                    and finish - start <= 120,
                    "Budget",
                )
                save(
                    ROOT / f"{i}.json",
                    {
                        "protocol": version,
                        "query": query,
                        "prefix": split - start,
                        "single": end - split,
                        "joint": finish - end,
                        "embed_peak": response["peak"],
                        "fusion_peak": peak,
                        "server_hwm": high_water(pid),
                        "consumer_hwm": high_water("self"),
                        "dense": dense,
                        "lex": lex,
                        "pair": pair,
                        "trace": trace,
                        "e5.unanimous": single,
                        "pair.unanimous": joint,
                    },
                )


def lane(args):
    asyncio.run(run_lane(*args))


def run():
    config, part, batches = inputs()
    require(config == read(PLAN), "Plan")
    items = list(enumerate(part["query"]))
    ROOT.mkdir(mode=0o700)
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(lane, [(items[i::JOBS], part, batches) for i in range(JOBS)]))
    seconds = time.monotonic() - start
    require(seconds <= config["seconds"] and inputs()[0] == config, "Drift")
    save(
        ROOT / "seal",
        {
            "plan": digest(PLAN),
            "seconds": seconds,
            "hashes": [digest(ROOT / f"{i}.json") for i, _ in items],
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, inputs()[0])
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit("Expected pin or run")
