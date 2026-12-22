"""Static Python-to-C++ retrieval, isolated from the earlier DLTrans outputs."""

import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, call, digest, require, server
from code_transfer import MODELS, POLICY, PROMPTS, encode, query, tokenizer
from code_transfer_score import METHODS, cost, quality
from contest_inventory import DATA, INDEX, load
from paired import interval, paired

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

WORK = DATA / "contest-trial"


def receipt():
    require(load("inventory") == json.loads(INDEX.read_text()), "Input drift")
    for name, pin in MODELS.items():
        state = verify_artifacts(name)
        require(state["revision"] == pin and state["status"] == "ok", "Provider")
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "inventory": digest(INDEX),
        "policy": POLICY,
        "models": MODELS,
        "prompts": PROMPTS,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "code_corpus.py",
                "code_transfer.py",
                "code_transfer_score.py",
                "contest_inventory.py",
                "paired.py",
                "m4_weekly.py",
                "retrieval_diagnostic.py",
            )
        },
        "case_seconds": 600,
        "scope": "All 221 test queries in Python against all 1008 C++ candidates. Text only. No execution. Opaque ID hash tie-break.",
        "methods": "Same chunking, normalized Jina embeddings, BM25, reciprocal rank fusion and mMARCO on 16 prefixes as DLTrans. Same budget. Audit PT, EN and CLI every 25 batches or queries.",
        "primary": "nDCG@10 on official IDs. Report paired deltas vs BM25 and before reranking. Bootstrap by query text. No replication claim for related tasks.",
    }


def order(corpus):
    return sorted(
        corpus, key=lambda k: hashlib.sha256(("v1/R04/contest/" + k).encode()).digest()
    )


async def trial():
    start = time.monotonic()
    pin = receipt()
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    corpus, queries = load("corpus"), load("queries")
    docs = [corpus[k] for k in order(corpus)]
    require(len(queries) == 221 and len(docs) == 1008, "Scope")
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require(PROMPTS.keys() <= caps["contracts"].keys(), "Capabilities")
        tok = tokenizer("mmarco-minilm")
        d, doc_cost = await encode(session, docs, "passage")
        q, q_cost = await encode(session, list(queries.values()), "query")
        require(doc_cost["representation"] == q_cost["representation"], "Space")
        scores = q @ d.T
        setup = time.monotonic() - start
        (WORK / "index.json").write_text(
            json.dumps({"docs": doc_cost, "queries": q_cost, "setup": setup})
        )
        for i, (key, value) in enumerate(queries.items()):
            rankings, timing = await query(session, tok, i, value, docs, scores[i])
            require(
                timing["seconds"] + setup / len(queries) <= pin["case_seconds"], "Cost"
            )
            with (WORK / f"rank-{i}.json").open("x") as f:
                json.dump([key, rankings, timing], f, allow_nan=False)
    require(receipt() == pin, "Drift")
    hashes = {p.name: digest(p) for p in WORK.iterdir()}
    with (WORK / "seal.json").open("x") as f:
        json.dump(hashes, f, sort_keys=True)


def score():
    seal = WORK / "seal.json"
    hashes = json.loads(seal.read_text())
    require(
        hashes.keys() == {p.name for p in WORK.iterdir() if p != seal}
        and all(digest(WORK / k) == v for k, v in hashes.items()),
        "Seal",
    )
    pin = json.loads((WORK / "receipt.json").read_text())
    require(receipt() == pin, "Drift")
    corpus, queries = load("corpus"), load("queries")
    ids = order(corpus)
    docs = [corpus[k] for k in ids]
    setup = json.loads((WORK / "index.json").read_text())
    rows = {}
    costs = []
    for i, k in enumerate(queries):
        key, r, timing = json.loads((WORK / f"rank-{i}.json").read_text())
        require(
            key == k
            and r.keys() == set(METHODS)
            and all(sorted(v) == list(range(len(ids))) for v in r.values()),
            "Ranking",
        )
        rows[key] = r
        costs.append(timing)
    labels = load("labels")
    target = {r["query-id"]: {ids.index(r["corpus-id"])} for r in labels}
    require(
        len(labels) == len(queries) == 221
        and target.keys() == queries.keys()
        and all(r["score"] == 1 for r in labels),
        "Labels",
    )
    results = {
        k: {m: quality(v, target[k], docs) for m, v in r.items()}
        for k, r in rows.items()
    }
    methods = {}
    for m in METHODS:
        methods[m] = {
            metric: fmean(r[m][metric] for r in results.values())
            for metric in ("ndcg10", "hit10", "hit16", "rr", "text_hit10")
        }
        methods[m]["ndcg_interval"] = interval(
            (queries[k], r[m]["ndcg10"], 1) for k, r in results.items()
        )
    contrasts = {}
    for a, b in (
        ("bm25", "jina"),
        ("bm25", "rrf"),
        ("jina", "rrf"),
        ("rrf", "cross"),
        ("rrf", "consensus"),
        ("cross", "consensus"),
    ):
        changes = [r[b]["hit10"] - r[a]["hit10"] for r in results.values()]
        contrasts[f"{b}_minus_{a}"] = {
            "ndcg10": paired(
                (queries[k], r[a]["ndcg10"], r[b]["ndcg10"]) for k, r in results.items()
            ),
            "gained": changes.count(1),
            "lost": changes.count(-1),
        }
    return {
        "receipt": pin,
        "sealed": digest(seal),
        "queries": len(queries),
        "corpus": len(docs),
        "query_groups": len(set(queries.values())),
        "distinct_texts": len(set(docs)),
        "setup": setup["setup"],
        "methods": methods,
        "contrasts": contrasts,
        "execution": {
            **{k: cost(setup[k]["calls"]) for k in ("docs", "queries")},
            "rerank": cost([r["cross"] for r in costs]),
        },
        "shortened": sum(r["shortened"] for r in costs),
        "max_case_seconds": setup["setup"] / len(rows)
        + max(r["seconds"] for r in costs),
    }


if __name__ == "__main__":
    require(sys.argv[1:] in (["trial"], ["score"]), "Mode")
    if sys.argv[1] == "trial":
        asyncio.run(trial())
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))
