"""Interleaved three-provider service on pre-built MInDS-14 catalogues."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import bitext
import minds_replay as replay
import minds_trial as source
import title_vectors as vectors
from check import HERE, LOCK, call, digest, require, server, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

import model_pool_mcp
from examples.field_search import FieldSearch
from examples.reserved_review import ReservedReview
from examples.reserved_search import reserve
from examples.semantic_index import SemanticIndex
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = source.build.ROOT.parent / "reservedcheck"
PLAN = HERE / "reserved-check-plan.json"
DONE = ROOT / "sealed.json"
ARMS = ["full", "mcp", "local"]
MODELS = bitext.ENCODERS
LOCALES = source.build.SIZES
BUDGET = 600
SCOPE = "reserved-review"


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == SCOPE, "Consumer")
    before = network()
    installation = HERE / "results/offline-reservedcheck.json"
    wheel = ROOT.parent / "rebuilt-reservedcheck/model_pool_mcp-0.5.1-py3-none-any.whl"
    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix))
        and digest(wheel) == read(installation)["installation"]["candidate"]["wheel"],
        "Installation",
    )
    import hashlib

    with ZipFile(wheel) as archive:
        require(
            tree(package)
            == {
                k.split("/", 1)[1]: hashlib.sha256(archive.read(k)).hexdigest()
                for k in archive.namelist()
                if k.startswith("model_pool_mcp/") and not k.endswith("/")
            },
            "Package",
        )
    with bitext.store(MODELS):
        for m in MODELS:
            state = verify_artifacts(m)
            require(
                state["status"] == "ok" and state["revision"] == bitext.PINS[m],
                "Weights",
            )
        engine = fingerprint()
    require(
        digest(source.FILE) == read(replay.SOURCE)["proposals"]
        and digest(source.build.PLAN) == read(source.PLAN)["build"],
        "Sources",
    )
    return {
        "protocol": LOCK,
        "engine": engine,
        "network": before,
        "installation": digest(installation),
        "wheel": digest(wheel),
        "revisions": {k: bitext.PINS[k] for k in MODELS},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "reserved_trial.py",
                "reserved_score.py",
                "minds_replay.py",
                "minds_trial.py",
                "minds_vectors.py",
                "minds_read.py",
                "banking_vectors.py",
                "banking_missing.py",
                "title_vectors.py",
                "title_rank.py",
                "bitext.py",
                "check.py",
                "horizon_trial.py",
                "entity_validation.py",
                "olm_review.py",
                "delivery.py",
                "disconnected_trial.py",
                "squad_context.py",
                "../examples/reserved_review.py",
                "../examples/example_vote.py",
                "../examples/field_search.py",
                "../examples/reserved_search.py",
                "../examples/semantic_index.py",
            )
        },
        "catalogue": digest(source.build.WORK / "seal"),
        "reference": digest(source.FILE),
        "split": digest(source.PLAN),
        "credit": read(source.build.PLAN)["source"],
        "sizes": LOCALES,
        "arms": ARMS,
        "embedding": vectors.POLICY,
        "ranking": replay.POLICY,
        "seconds_per_fold": BUDGET,
        "design": "Open catalogue. All supplied PT/EN transcripts, same five folds. BM25 then E5 then MiniLM, two protected leaders each, eight distinct unanimous examples. Full, MCP guard, local guard. Rotate order by fold. One resident MCP process, fresh query embeddings packed in groups up to 16 per model per fold per arm. No query cache or retry.",
        "cost": "Include lexical search, guard, preview, analyze, ranking, consumer vote and validation. Shared prebuilt passage index and parity outside arm time. One step per request with model and native ceilings. 600 s per fold across arms including parity. Measure both loads and queries, elapsed service time and worker peak. No latency per item inferred.",
        "criterion": "Zero lost, changed or new proposals relative to full and prior per language. Strictly fewer loads and lower total service time in each language vs full. Also compare to same check in consumer. No promotion or new independent population.",
    }


def inventories():
    parts = source.build.inventory()
    texts = parts["query"]
    labels = source.population(texts)
    buckets, _ = source.build.audit(parts)
    data = source.load()["results"]
    for locale in LOCALES:
        for fold in range(5):
            support, test = source.folds(texts, locale, fold)
            train = [k for k in support if labels[k] not in source.build.withheld()]
            ref = data[locale][str(fold)]["open"]
            require(
                ref["index"] == seal(train) and set(ref["rows"]) == set(test), "Fold"
            )
            docs = [texts[k] for k in train]
            voter = ReservedReview(docs, [labels[k] for k in train])
            require(
                set(voter.keys).isdisjoint(
                    source.build.base.normalize(texts[k]) for k in test
                ),
                "Leakage",
            )
            train_set = set(train)
            yield (
                locale,
                fold,
                voter,
                {k: texts[k] for k in test},
                ref,
                buckets,
                [k in train_set for k in texts],
                docs,
            )


def order(i):
    n = i % len(ARMS)
    return ARMS[n:] + ARMS[:n]


def local_stop(voter, rows):
    return len({voter.labels[i] for row in rows for i in row[:2]}) > 1


def validate(out, req, voter, rows, scope):
    if len(rows) == 3:
        expected = reserve(
            dict(zip(source.NAMES, rows, strict=True)), size=len(voter.keys)
        )
        replay.audit(out, req, expected)
        return voter.ballot(expected)[1]
    stop = voter.should_stop(out, rows, scope)
    ex = out["execution"]
    (e,) = out["evidence"]
    (op,) = out["operations"]
    p = e["provenance"]
    require(
        ex["steps"] == ["rerank"]
        and ex["steps_used"] == 1
        and ex["generative_calls"]
        == ex["models_loaded"]
        == ex["peak_tree_rss_kib"]
        == 0
        and op["evidence_id"] == e["id"]
        and e["capability"] == "rerank"
        and out["result_evidence"] == {"rerank": [e["id"]]}
        and not e["depends_on"]
        and p == op["provenance"]
        and p["scope"] == scope
        and p["engine"] == "rank_fusion"
        and p["method"] == "reserved_unanimity"
        and p["skip_remaining"] is stop
        and stop == local_stop(voter, rows)
        and "protected_groups" not in json.dumps(out),
        "Trace",
    )
    return stop


async def decide(s, voter, rows, scope, parity=False):
    req = {
        "inputs": voter.inputs(rows, scope),
        "capabilities": ["rerank"],
        "policy": replay.POLICY,
    }
    pre = await call(s, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and pre["execution"]["steps_used"] == pre["execution"]["models_loaded"] == 0
        and pre["planning"]["steps"] == ["rerank"]
        and "protected_groups" not in json.dumps(pre),
        "Preview",
    )
    if len(rows) < 3:
        require(
            pre["planning"]["rank_fusion"]["method"] == "reserved_unanimity", "Guard"
        )
    out = await call(s, "analyze", {"request": req})
    value = validate(out, req, voter, rows, scope)
    if parity:
        for p in [*replay.PROMPTS, None]:
            reply = (
                await call(
                    s,
                    "ask",
                    {
                        "instruction": p,
                        "presentation": "diagnostic",
                        "inputs": req["inputs"],
                        "policy": req["policy"],
                    },
                )
                if p
                else await asyncio.to_thread(replay.cli, req)
            )
            require(
                validate(reply, req, voter, rows, scope) == value
                and reply["result"] == out["result"],
                "Parity",
            )
        denied = await call(
            s,
            "analyze",
            {"request": {**req, "policy": {**req["policy"], "risk": "critical"}}},
        )
        require(
            not denied.get("result")
            and denied["status"] != "ok"
            and not denied["execution"]["steps_used"],
            "Critical",
        )
    return value, seal([req, out["result"], out["result_evidence"]])


async def embed(s, home, m, docs, edge=False):
    original = vectors.call
    cli = vectors.transport.cli

    async def multi(session, tool, args):
        if tool in ("preview", "analyze"):
            args = {"request": {**args["request"], "language": "multilingual"}}
        return await original(session, tool, args)

    with (
        patch.object(vectors, "call", multi),
        patch.object(
            vectors.transport,
            "cli",
            lambda req: cli({**req, "language": "multilingual"}),
        ),
    ):
        return await vectors.encode(s, (m, "query", 0, docs, edge), home)


async def serve(s, home, voter, queries, indexes, lexical, scopes, arm):
    start = time.monotonic()
    lists = {k: [lexical.search(t, limit=16)] for k, t in queries.items()}
    active = list(queries)
    receipts = {k: [] for k in queries}
    proposals = dict.fromkeys(queries)
    batches = {m: [] for m in MODELS}
    for model in MODELS:
        if arm != "full":
            keep = []
            for k in active:
                if arm == "mcp":
                    stop, proof = await decide(s, voter, lists[k], scopes[k])
                    receipts[k].append(proof)
                else:
                    stop = local_stop(voter, lists[k])
                if not stop:
                    keep.append(k)
            active = keep
        for offset in range(0, len(active), 16):
            keys = active[offset : offset + 16]
            row = await embed(s, home, model, [queries[k] for k in keys])
            rankings = indexes[model].search(row["result"], limit=16)
            for k, r in zip(keys, rankings, strict=True):
                lists[k].append(r)
            batches[model].append(
                {
                    "size": len(keys),
                    "seconds": row["seconds"],
                    "peak": row["peak"],
                    "input": row["input"],
                }
            )
    for k in active:
        proposals[k], trace = await decide(s, voter, lists[k], scopes[k])
        receipts[k].append(trace)
    return {
        "lists": lists,
        "proposals": proposals,
        "receipts": receipts,
        "batches": batches,
        "seconds": time.monotonic() - start,
    }


async def run():
    config = pin()
    require(config == read(PLAN), "Plan drift")
    save(ROOT / "started", {"plan": digest(PLAN)})
    hashes = {}
    with bitext.store(MODELS) as home:
        async with server() as (s, version):
            info = (await call(s, "capabilities", {}))["contracts"]
            require(
                "reserved_unanimity" in info["rerank"] and "embed" in info, "Discovery"
            )
            for j, (lang, f, voter, queries, ref, buckets, keep, docs) in enumerate(
                inventories()
            ):
                start = time.monotonic()
                async with asyncio.timeout(BUDGET):
                    lexical = FieldSearch(docs)
                    indexes = {
                        m: SemanticIndex(
                            source.filter_batches(buckets[m]["passage"], keep),
                            size=len(docs),
                        )
                        for m in MODELS
                    }
                    scopes = {k: seal([ref["index"], k]) for k in queries}
                    results = {}
                    for arm in order(j):
                        results[arm] = await serve(
                            s, home, voter, queries, indexes, lexical, scopes, arm
                        )
                        print(
                            lang, f, arm, round(results[arm]["seconds"], 3), flush=True
                        )
                    if f == 0:
                        key = next(iter(queries))
                        for n in range(1, 4):
                            await decide(
                                s,
                                voter,
                                results["full"]["lists"][key][:n],
                                scopes[key],
                                True,
                            )
                        for m in MODELS:
                            await embed(s, home, m, list(queries.values())[:16], True)
                path = ROOT / f"{lang}-{f}.json"
                elapsed = time.monotonic() - start
                require(elapsed <= BUDGET, "Fold budget")
                save(path, {"results": results, "seconds": elapsed, "order": order(j)})
                hashes[path.name] = digest(path)
    require(pin() == config, "Drift")
    save(DONE, {"plan": digest(PLAN), "protocol": version, "hashes": hashes})


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["--run"]:
        asyncio.run(run())
    else:
        raise SystemExit(2)
