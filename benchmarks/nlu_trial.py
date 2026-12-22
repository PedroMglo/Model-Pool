"""Reproducible large-fold search. Each query only sees its own support."""

import asyncio
import sys
import time
from itertools import combinations
from unittest.mock import patch

import bitext
import minds_replay as replay
import nlu_vectors as build
import numpy as np
import title_rank
from check import HERE, call, digest, require, server
from entity_validation import cli
from horizon_trial import save
from squad_context import read

from examples.field_search import FieldSearch
from examples.multi_intents import MultiIntentReview, labels
from examples.semantic_index import _batch, combine
from model_pool_mcp.qualification import seal

PLAN = HERE / "nlu-review-plan.json"
ROOT = build.ROOT / "review"
SINGLES = ("bm25", "e5", "mini")
TEAMS = {"+".join(group): group for n in (2, 3) for group in combinations(SINGLES, n)}
PRIMARY = "+".join(SINGLES) + ".agreement"
FOLDS = [(domain, i) for domain in build.SIZES for i in range(10)]
SECONDS = 900


def plan():
    return {
        "build": digest(build.PLAN),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "nlu_trial.py",
                "nlu_score.py",
                "minds_replay.py",
                "paired.py",
                "../examples/multi_intents.py",
                "../examples/semantic_index.py",
                "../examples/field_search.py",
                "../examples/passage_index.py",
            )
        },
        "policy": replay.POLICY,
        "prompts": replay.PROMPTS,
        "seconds": SECONDS,
        "score_seconds": SECONDS,
        "arms": list(SINGLES),
        "teams": {k: list(v) for k, v in TEAMS.items()},
        "primary": PRIMARY,
        "diagnostic": "Only after sealing all proposals, count whether any single example had the exact set and whether their union contained all expected labels, for each list and across providers. Separate primary errors by availability across the three top threes. Not a classifier.",
        "ranking": "Descending normalized cosine and word BM25. Ties by sealed source row ID. Top 16 each. Fuse all pairs and triple via MCP unreserved RRF k=60 limit 8. Verify CLI and bilingual ask for first and last query per fold and team. All single and team ballots use the first three. Empty or incomplete votes withhold. Additional first neighbor baseline.",
        "voting": "Two of three per label, exact unanimous top three, agreement on identical majority sets across providers, and majority across the three majority sets. No minimum score or parameter fitting. Never count an empty proposal as a success. Missing intent field means no annotated intent. Deduplicate label names.",
        "score": "Per domain and pooled, split truth into none, one, multiple. Exact nonempty set precision = exact/proposed. Coverage = proposed/all. A nonempty wrong proposal costs ten even if partially right. Withheld nonempty truth costs one. Price sensitivity 1,50. Also measure individual label precision, recall and F1, exact on multi-label requests and harmful changes. Bootstrap grouped paired differences with shared text folds linked. Folds share support, intervals descriptive only. Both domains must pass separately. Supplemental consumer, human review only.",
    }


def check():
    require(build.plan() == read(build.PLAN) and plan() == read(PLAN), "Plan drift")


def matrices():
    parts = build.parts()
    with patch.multiple(
        build.vectors,
        WORK=build.WORK,
        PLAN=build.PLAN,
        JOBS=build.JOBS,
        SHARED_SECONDS=build.SECONDS,
    ):
        buckets, costs = title_rank.audit_build(parts)
    output = {}
    for name, key in zip(build.vectors.NAMES, SINGLES[1:], strict=True):
        identity = None
        output[key] = {}
        for role, files in buckets[name].items():
            blocks = []
            for path, h in files:
                result = title_rank.checked(path, h)["result"]
                identity, matrix = _batch(result, role, identity)
                blocks.append(matrix)
            m = np.concatenate(blocks)
            require(m.shape == (len(parts[role]), 384), "Matrix")
            output[key][role] = m
        costs["by_model"][name]["representation"] = identity
    return output, costs


def normalize(text):
    return " ".join(text.casefold().split())


def annotations(domain, folds):
    out = {}
    for i in folds:
        for j, r in enumerate(read(build.ROOT / domain / f"fold{i}.json")):
            values = r.get("intents", [])
            require(isinstance(values, list), "Intents")
            out[seal([domain, i, j])] = labels(sorted(set(values)))
    return out


def partition(rows, domain, f):
    held = [2 * f, 2 * f + 1]
    reference = annotations(domain, [i for i in range(20) if i not in held])
    test = [k for k, (d, i, _, _) in rows.items() if d == domain and i in held]
    forbidden = {normalize(rows[k][-1]) for k in test}
    first = {}
    conflicts = set()
    overlap = 0
    for k, data in rows.items():
        if k not in reference:
            continue
        key = normalize(data[-1])
        if key in forbidden:
            overlap += 1
        elif reference[first.setdefault(key, k)] != reference[k]:
            conflicts.add(key)
    keep = [k for key, k in first.items() if key not in conflicts]
    docs = [rows[k][-1] for k in keep]
    require(
        len(keep) >= 16
        and test
        and set(test).isdisjoint(reference)
        and len(reference) + len(test) == build.SIZES[domain],
        "Partition",
    )
    voter = MultiIntentReview(docs, [reference[k] for k in keep])
    stats = {
        "support": len(keep),
        "test": len(test),
        "removed_matches": overlap,
        "repeated": len(reference) - overlap - len(first),
        "conflicting_groups": len(conflicts),
    }
    return test, keep, docs, voter, stats


def search(rows, positions, matrices, test, keep, docs):
    start = time.monotonic()
    bm = FieldSearch(docs)
    ranks = {k: {"bm25": bm.search(rows[k][-1], limit=16)} for k in test}
    elapsed = {"bm25": time.monotonic() - start}
    for name, m in matrices.items():
        start = time.monotonic()
        q = m["query"][[positions[k] for k in test]]
        p = m["passage"][[positions[k] for k in keep]]
        for k, scores in zip(test, q @ p.T, strict=True):
            ranks[k][name] = np.argsort(-scores, kind="stable")[:16].tolist()
        elapsed[name] = time.monotonic() - start
    return ranks, elapsed


def fusion(singles, group, size, key):
    subset = {name: singles[name] for name in group}
    target = combine(subset, size=size, limit=8)
    inputs = {
        "retrieval_mode": "rank_fusion",
        "rank_fusion": {
            "size": size,
            "lists": [{"positions": v, "scope": key} for v in subset.values()],
            "limit": 8,
            "reserve": False,
        },
    }
    req = {
        "language": "en",
        "policy": replay.POLICY,
        "capabilities": ["rerank"],
        "inputs": inputs,
    }
    return req, target


async def fuse(session, req, target, edge):
    start = time.monotonic()
    pre = await call(session, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and pre["planning"]["steps"] == ["rerank"]
        and pre["execution"]["steps_used"] == pre["execution"]["models_loaded"] == 0,
        "Preview",
    )
    response = await call(session, "analyze", {"request": req})
    result = replay.audit(response, req, target)
    elapsed = time.monotonic() - start
    if edge:
        for instruction in [*replay.PROMPTS, None]:
            out = (
                await call(
                    session,
                    "ask",
                    {
                        "instruction": instruction,
                        "inputs": req["inputs"],
                        "policy": replay.POLICY,
                        "presentation": "diagnostic",
                    },
                )
                if instruction
                else await asyncio.to_thread(cli, req)
            )
            require(replay.audit(out, req, target) == result, "Parity")
    require(time.monotonic() - start < 60, "Timeout")
    return [r["index"] for r in result["ranking"]], {
        "seconds": elapsed,
        "trace": seal([req, result]),
        "edge": edge,
    }


async def run():
    start = time.monotonic()
    check()
    ROOT.mkdir(mode=0o700)
    rows = build.rows()
    positions = {k: i for i, k in enumerate(rows)}
    embeddings, _ = matrices()
    hashes = {}
    with bitext.store([]):
        async with server() as (session, _):
            require(
                "rank_fusion"
                in (await call(session, "capabilities", {}))["contracts"]["rerank"][
                    "retrieval_mode"
                ],
                "Discovery",
            )
            for domain, f in FOLDS:
                name = f"{domain}-{f}"
                test, keep, docs, voter, stats = partition(rows, domain, f)
                ranks, times = search(rows, positions, embeddings, test, keep, docs)
                scope = seal(keep)
                results = {}
                for i, k in enumerate(test):
                    key = seal([scope, k, rows[k][-1]])
                    teams = {}
                    audit = {}
                    for arm, group in TEAMS.items():
                        req, target = fusion(ranks[k], group, len(keep), key)
                        teams[arm], audit[arm] = await fuse(
                            session, req, target, i in (0, len(test) - 1)
                        )
                    proposals = voter.compare(ranks[k], teams)
                    results[k] = {
                        "single": ranks[k],
                        "teams": teams,
                        "audit": audit,
                        "votes": proposals,
                    }
                save(
                    ROOT / name,
                    {
                        "support": scope,
                        "partition": stats,
                        "results": results,
                        "seconds": times,
                    },
                )
                hashes[name] = digest(ROOT / name)
                print(name, len(test), flush=True)
    check()
    require(time.monotonic() - start <= SECONDS, "Ranking budget")
    save(
        ROOT / "seal",
        {
            "plan": digest(PLAN),
            "build": digest(build.WORK / "seal"),
            "hashes": hashes,
            "seconds": time.monotonic() - start,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        require(build.plan() == read(build.PLAN), "Vectors")
        save(PLAN, plan())
    elif sys.argv[1:] == ["--run"]:
        asyncio.run(run())
    else:
        raise SystemExit(2)
