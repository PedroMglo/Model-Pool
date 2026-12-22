"""Separate builds on the Snips small-training split. Never dispatch example instructions."""

import asyncio
import hashlib
import json
import os
import sys
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import hint_trial
import minds_replay
import title_rank
import title_vectors as vectors
from check import HERE, LOCK, call, digest, require, server, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

import model_pool_mcp
from examples.example_vote import ExampleVote
from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/snips"
PLAN = HERE / "snips-plan.json"
SOURCE = ROOT / "sonos.tar.gz"
REV = "b86ac7f1577868c42158d0dec77db50956046696"
DATA = "2017-06-custom-intent-engines"
NAMES = [
    "AddToPlaylist",
    "BookRestaurant",
    "GetWeather",
    "PlayMusic",
    "RateBook",
    "SearchCreativeWork",
    "SearchScreeningEvent",
]
ABSENT = min(
    NAMES, key=lambda k: hashlib.sha256(("v1/snips/" + k).encode()).hexdigest()
)
E5, MINI = bitext.ENCODERS
ARMS = {"bm25": None, "e5": E5, "pair": E5, "mini": MINI, "adaptive": E5}
JOBS = 4
SECONDS = 900


def inventory():
    require(
        digest(SOURCE)
        == "1d5589f26edd465d63a61b0c90ba5db80e725b4a7f00a6ee4bd5d819f6966148"
        and digest(ROOT / "tree.json")
        == "29fadbe745f177fd0498e001a38c57e135af7dda2c8578a0deb88c6c917bbf96",
        "Archive",
    )
    meta = read(ROOT / "tree.json")
    require(
        not meta["truncated"]
        and meta["sha"] == "5594054e97d728c7afc14606368d63166796f145",
        "Revision",
    )
    entries = {e["path"]: e for e in meta["tree"]}
    hashes = {}
    with tarfile.open(SOURCE) as tar:
        for label in NAMES:
            for role in ("train", "validate"):
                key = f"{DATA}/{label}/{role}_{label}.json"
                blob = tar.extractfile(f"nlu-benchmark-{REV}/{key}").read()
                require(
                    len(blob) == entries[key]["size"]
                    and hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
                    == entries[key]["sha"],
                    "Git blob",
                )
                hashes[key] = hashlib.sha256(blob).hexdigest()
    return hashes


def plan():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "snips-review", "Consumer")
    installed = Path(model_pool_mcp.__file__).parent
    delivery = HERE / "results/delivery-selectiontrace.json"
    require(
        installed.is_relative_to(Path(sys.prefix))
        and tree(installed) == read(delivery)["package"],
        "Installation",
    )
    engines = {}
    for name in (E5, MINI):
        with bitext.store([name]):
            a = verify_artifacts(name)
            require(
                a["status"] == "ok" and a["revision"] == bitext.PINS[name], "Weights"
            )
            engines[name] = fingerprint()
    return {
        "protocol": LOCK,
        "engines": engines,
        "weights": {name: bitext.PINS[name] for name in engines},
        "delivery": digest(delivery),
        "network": network(),
        "python": sys.version,
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "source": "Coucke et al. Snips Voice Platform, 2018. sonos/nlu-benchmark, CC0 1.0, June 2017 custom intent engines. English intent routing adaptation, not official slot filling.",
        "revision": REV,
        "archive": digest(SOURCE),
        "files": inventory(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "snips_trial.py",
                "snips_score.py",
                "check.py",
                "delivery.py",
                "bitext.py",
                "disconnected_trial.py",
                "entity_validation.py",
                "hint_trial.py",
                "minds_replay.py",
                "title_vectors.py",
                "title_rank.py",
                "squad_context.py",
                "horizon_trial.py",
                "paired.py",
                "faquad_score.py",
                "../examples/example_vote.py",
                "../examples/field_search.py",
                "../examples/passage_index.py",
                "../examples/semantic_index.py",
            )
        },
        "arms": [[k, v] for k, v in ARMS.items()],
        "jobs": JOBS,
        "arm_seconds": SECONDS,
        "total_seconds": len(ARMS) * SECONDS,
        "policy": [vectors.POLICY, minds_replay.POLICY],
        "prompts": [vectors.PROMPTS, minds_replay.PROMPTS],
        "excluded_intent": ABSENT,
        "population": "All 7 validate files (700 requests). All 300 per class in small train except the minimum SHA256(v1/snips/<label>). Six classes, 1800 examples. Hash order, no full train. No label supplied to MCP. Report full and casefold whitespace train-disjoint, no tuning or retries.",
        "design": "Each arm independent, sequential. Four single-thread lanes, new stdio servers and index per arm. Full arm budget includes checks and setup. BM25 is local. Preview and analyze all batches of up to 16, PT/EN ask and CLI at endpoints. Rank fusion by MCP over top 16, no reservation. Require eight distinct uncontested examples unanimously agreeing. Adaptive stops on BM25 unanimity else requires fused unanimity and no conflict with BM25 majority. No model called for early stops.",
        "primary": "Pair vs E5, MiniLM and BM25. Require both views >=98% precision and >=30% coverage, lower loss than withholding and strictly positive lower endpoint on paired savings at price 10 against each control. At least one neural individual must itself qualify. Bootstrap 2000 clusters by intent. Sensitivity prices 1 and 50. Report recovered, lost, shared and introduced errors. One origin only. No promotion.",
        "secondary": "Adaptive vs pair. Require same quality gates, no additional loss or errors in either view and fewer encoded queries and fewer primary query batches. Separate first batch per lane. No single-request latency or aggregate memory claim.",
    }


def data():
    passages, questions = [], []
    with tarfile.open(SOURCE) as tar:
        for label in NAMES:
            for role in ("train", "validate"):
                if label == ABSENT and role == "train":
                    continue
                key = f"nlu-benchmark-{REV}/{DATA}/{label}/{role}_{label}.json"
                blob = tar.extractfile(key).read()
                try:
                    decoded = blob.decode("utf-8-sig")
                except UnicodeDecodeError:
                    decoded = blob.decode("cp1252")
                rows = json.loads(decoded)[label]
                require(len(rows) == (300 if role == "train" else 100), "Split size")
                for i, row in enumerate(rows):
                    text = "".join(p["text"] for p in row["data"]).strip()
                    require(text and len(text) <= 900, "Text")
                    (passages if role == "train" else questions).append(
                        (seal([role, label, i]), text, label)
                    )
    p, q = sorted(passages), sorted(questions)
    require(len(p) == 1800 and len(q) == 700, "Population")
    return (
        [t for _, t, _ in p],
        [k for _, _, k in p],
        [t for _, t, _ in q],
        [k for _, _, k in q],
    )


def prepare(arm, docs, voter, queries):
    lexical = {}
    pending = list(range(len(queries)))
    if arm in ("bm25", "pair", "adaptive"):
        index = FieldSearch(docs)
        lexical = {i: index.search(q, limit=16) for i, q in enumerate(queries)}
    if arm == "adaptive":
        pending = [i for i in pending if voter.ballot(lexical[i][:8])[1] is None]
    if arm == "bm25":
        pending = []
    parts = {
        "passage": dict(enumerate(docs)),
        "query": {i: queries[i] for i in pending},
    }
    return lexical, pending, parts


def lane(args):
    folder, model, tasks = args
    with patch.multiple(vectors, WORK=folder, NAMES=[model]):
        vectors.execute(tasks)


def build(arm, parts):
    model = ARMS[arm]
    folder = ROOT / arm
    start = time.monotonic()
    with patch.object(vectors, "NAMES", [model]):
        tasks = list(enumerate(vectors.batches(parts)))
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(lane, [(folder, model, tasks[i::JOBS]) for i in range(JOBS)]))
    hashes = [digest(folder / f"{i}.json") for i, _ in tasks]
    save(
        folder / "seal",
        {"plan": digest(PLAN), "hashes": hashes, "seconds": time.monotonic() - start},
    )


def rankings(arm, parts):
    model = ARMS[arm]
    with patch.multiple(vectors, WORK=ROOT / arm, PLAN=PLAN, NAMES=[model], JOBS=JOBS):
        buckets, stats = title_rank.audit_build(parts)
    batches = buckets[model]
    index = SemanticIndex(
        (title_rank.checked(*p)["result"] for p in batches["passage"]),
        size=len(parts["passage"]),
    )
    ranks = [
        ranking
        for p in batches["query"]
        for ranking in index.search(title_rank.checked(*p)["result"], limit=16)
    ]
    return dict(zip(parts["query"], ranks, strict=True)), stats


async def combine(lexical, dense, docs, queries):
    results = {}
    scope = seal(docs)
    with bitext.store([]):
        async with server() as (session, _):
            require(
                "rerank" in (await call(session, "capabilities", {}))["contracts"],
                "Fusion",
            )
            for j, i in enumerate(dense):
                key = seal([scope, i, queries[i]])
                t = time.monotonic()
                rank, trace = await hint_trial.fuse(
                    session,
                    len(docs),
                    key,
                    lexical[i],
                    dense[i],
                    j in (0, len(dense) - 1),
                )
                results[str(i)] = {
                    "rank": rank,
                    "trace": trace,
                    "seconds": time.monotonic() - t,
                }
    return results


def decide(voter, arm, lexical, dense, fused, n):
    decisions = []
    for i in range(n):
        if arm in ("e5", "mini"):
            votes = dense[i][:8]
        elif arm == "bm25":
            votes = lexical[i][:8]
        elif arm == "adaptive":
            order = [lexical[i][:8]]
            if i in dense:
                order.append(fused[str(i)]["rank"])
            choice, count, reason = voter.cascade(order)
            require(count == len(order), "Unnecessary escalation")
            decisions.append([choice, reason])
            continue
        else:
            votes = fused[str(i)]["rank"]
        choice = voter.ballot(votes)[1]
        decisions.append(
            [choice, "unanimous" if choice is not None else "insufficient"]
        )
    return decisions


def run():
    pin = plan()
    require(read(PLAN) == pin, "Plan")
    docs, labels, queries, _ = data()
    for arm, model in ARMS.items():
        start = time.monotonic()
        folder = ROOT / arm
        folder.mkdir(mode=0o700)
        voter = ExampleVote(docs, labels)
        lexical, pending, parts = prepare(arm, docs, voter, queries)
        dense, fused = {}, {}
        if model and pending:
            build(arm, parts)
            dense, _ = rankings(arm, parts)
        if arm in ("pair", "adaptive") and dense:
            fused = asyncio.run(combine(lexical, dense, docs, queries))
        proposals = decide(voter, arm, lexical, dense, fused, len(queries))
        save(folder / "proposals", {"fused": fused, "votes": proposals})
        elapsed = time.monotonic() - start
        require(elapsed <= SECONDS and plan() == pin, "Drift or budget")
        save(
            folder / "receipt",
            {
                "plan": digest(PLAN),
                "proposals": digest(folder / "proposals"),
                "build": digest(folder / "seal") if dense else None,
                "seconds": elapsed,
            },
        )
        print(arm, round(elapsed, 2), flush=True)
    save(ROOT / "sealed", {k: digest(ROOT / k / "receipt") for k in ARMS})


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["--run"]:
        run()
    else:
        raise SystemExit(2)
