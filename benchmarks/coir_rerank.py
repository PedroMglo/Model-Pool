"""Evaluate the fixed mMARCO model on sealed BM25 shortlists, never on labels."""

import asyncio
import hashlib
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from statistics import fmean

import numpy as np
from check import HERE, LOCK, call, digest, require, server
from code_transfer import MODELS, POLICY, PROMPTS, chunks, invoke, ranks, tokenizer
from coir_lexical import DATA, INDEX, LIMIT, SIZE, WORK, load, measure, prepare, read
from paired import paired

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

MODEL = "mmarco-minilm"
ROOT = DATA / "reordered"


def receipt(tag):
    base = WORK / tag
    prior = read(base / "receipt.json")
    seal = read(base / "seal.json")
    require(
        digest(base / "receipt.json") == seal["receipt"]
        and digest(base / "ranks.jsonl") == seal["ranks"]
        and prior["inventory"] == digest(INDEX)
        and prior["adapter"] == digest(HERE / "coir_lexical.py"),
        "Lexical source",
    )
    state = verify_artifacts(MODEL)
    require(state["status"] == "ok" and state["revision"] == MODELS[MODEL], "Model")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "inventory": digest(INDEX),
        "lexical": digest(base / "seal.json"),
        "task": tag,
        "model": state["revision"],
        "policy": POLICY,
        "prompts": PROMPTS["rerank"],
        "case_seconds": LIMIT,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "coir_lexical.py",
                "code_transfer.py",
                "m4_weekly.py",
                "paired.py",
                "retrieval_diagnostic.py",
                "coir_sources.py",
            )
        },
        "scope": "Joint. All test queries over complete corpus. Use the first 240 tokens within 8000 characters of the query and each of 16 lexical hits, mMARCO and RRF k=60 over lexical positions and mean tied logit ranks. If empty, record explicit failure and use original order. PT/EN/CLI parity every 25 queries starting at zero. No code execution. No fitting.",
    }


def prefix(tok, text):
    return next(chunks(tok, text[:8000], 240), "")


def reorder(ids, ranking):
    require(
        len(ids) == SIZE and sorted(h["index"] for h in ranking) == list(range(SIZE)),
        "Permutation",
    )
    logits = np.array([h["score"] for h in sorted(ranking, key=lambda h: h["index"])])
    require(np.isfinite(logits).all(), "Logits")
    merged = 1 / (61 + np.arange(SIZE)) + 1 / (60 + ranks(logits))
    return {
        k: [ids[i] for i in sorted(range(SIZE), key=lambda j: -v[j])]
        for k, v in (("cross", logits), ("rrf", merged))
    }


async def run(tag):
    start = time.monotonic()
    work = ROOT / tag
    pin = receipt(tag)
    work.mkdir(parents=True)
    (work / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    base = WORK / tag
    initial = read(base / "seal.json")
    docs = load(tag, "corpus")
    ids = sorted(
        docs,
        key=lambda k: hashlib.sha256(("v1/R04/" + tag + "/" + k).encode()).digest(),
    )
    queries = load(tag, "queries")
    tok = tokenizer(MODEL)
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require("rerank" in caps["contracts"], "Discovery")
        setup = time.monotonic() - start + initial["setup"]
        with (base / "ranks.jsonl").open() as f:
            for i, ((key, text), line) in enumerate(
                zip(queries.items(), f, strict=True)
            ):
                tick = time.monotonic()
                q, top, checksum, elapsed = json.loads(line)
                require(key == q, "Order")
                inputs = [text] + [docs[ids[j]] for j in top]
                snippets = [prefix(tok, s) for s in inputs]
                methods = {"bm25": top}
                if all(snippets):
                    r, cost = await invoke(
                        session,
                        "rerank",
                        {"query": snippets[0], "passages": snippets[1:]},
                        i % 25 == 0,
                    )
                    require(cost["loads"] == 1, "Unexpected provider count")
                    methods.update(reorder(top, r["ranking"]))
                else:
                    cost = {"failure": "empty_input"}
                    methods.update(cross=top, rrf=top)
                cost["shortened"] = sum(
                    a.strip() != b for a, b in zip(inputs, snippets, strict=True)
                )
                cost["case_seconds"] = (
                    time.monotonic() - tick + elapsed + setup / len(queries)
                )
                require(cost["case_seconds"] <= LIMIT, "Budget")
                with (work / f"{i}.json").open("x") as out:
                    json.dump([q, methods, cost, checksum], out, allow_nan=False)
    require(receipt(tag) == pin, "Drift")
    hashes = {p.name: digest(p) for p in work.iterdir()}
    with (work / "seal.json").open("x") as f:
        json.dump({"setup": setup, "hashes": hashes}, f, sort_keys=True)


def evaluate(tag):
    work = ROOT / tag
    seal = read(work / "seal.json")
    pin = receipt(tag)
    require(
        all(v == digest(work / k) for k, v in seal["hashes"].items())
        and pin == read(work / "receipt.json"),
        "Ranking seal",
    )
    queries, ids, index = prepare(tag)
    positions = {k: i for i, k in enumerate(ids)}
    refs = defaultdict(dict)
    labels = load(tag, "test")
    for row in labels:
        if row["score"] > 0:
            refs[row["query-id"]][positions[row["corpus-id"]]] = row["score"]
    outcomes = defaultdict(list)
    costs = []
    for i, (k, text) in enumerate(queries.items()):
        q, methods, cost, checksum = read(work / f"{i}.json")
        scores = index.scores(text)
        require(k == q and hashlib.sha256(scores).hexdigest() == checksum, "Recompute")
        costs.append(cost)
        if k not in refs:
            continue
        baseline = measure(scores, methods["bm25"], refs[k])
        for method, order in methods.items():
            require(sorted(order) == sorted(methods["bm25"]), "Shortlist")
            ideal = sum(
                v / math.log2(j + 2)
                for j, v in enumerate(sorted(refs[k].values(), reverse=True)[:10])
            )
            ndcg = (
                sum(
                    refs[k].get(idx, 0) / math.log2(j + 2)
                    for j, idx in enumerate(order[:10])
                )
                / ideal
            )
            rr = next(
                (1 / (j + 1) for j, idx in enumerate(order) if idx in refs[k]),
                baseline["rr"],
            )
            outcomes[method].append((text, ndcg, rr))
    times = sorted(c["seconds"] for c in costs if "seconds" in c)
    scores = {
        name: {
            "ndcg10": fmean(n for _, n, _ in v),
            "rr": fmean(r for _, _, r in v),
            "hit10": sum(r >= 0.1 for _, _, r in v),
        }
        for name, v in outcomes.items()
    }
    paired_results = {
        k: paired(
            (t, a, b) for (t, a, _), (_, b, _) in zip(outcomes["bm25"], v, strict=True)
        )
        for k, v in outcomes.items()
        if k != "bm25"
    }
    return {
        "receipt": pin,
        "sealed": digest(work / "seal.json"),
        "queries": len(queries),
        "corpus": len(ids),
        "judged": len(outcomes["bm25"]),
        "missing": len(refs.keys() - queries.keys()),
        "relations": len(labels),
        "setup": seal["setup"],
        "seconds": sum(times),
        "p50": times[len(times) // 2],
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "peak_kib": max(c.get("peak_kib") or 0 for c in costs),
        "failures": len(costs) - len(times),
        "audits": sum(c.get("audit", False) for c in costs),
        "shortened": sum(c["shortened"] for c in costs),
        "max_case": max(c["case_seconds"] for c in costs),
        "scores": scores,
        "versus_bm25": paired_results,
    }


if __name__ == "__main__":
    os.umask(0o077)
    tag = sys.argv[1]
    require(tag in read(INDEX)["trials"], "Task")
    asyncio.run(run(tag))
    print(json.dumps(evaluate(tag), indent=2, allow_nan=False))
