"""Static retrieval over DLTrans. Never execute, print or render source snippets."""

import asyncio
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from check import HERE, LOCK, call, digest, require, server
from code_corpus import DATA, INDEX, inventory, load
from m4_weekly import cli
from retrieval_diagnostic import PINS

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.retrieval import lexical

WORK = DATA / "trial"
POLICY = {"max_seconds": 90, "max_threads": 2, "max_steps": 1, "max_mib": 3500}
MODELS = {
    "jina-code": "516f4baf13dec4ddddda8631e019b5737c8bc250",
    "mmarco-minilm": PINS["mmarco-minilm"],
}
PROMPTS = {
    "embed_code": ["Cria embeddings de código", "Create code embeddings"],
    "rerank": ["Reordena as passagens", "Rerank the passages"],
}


def receipt():
    require(inventory() == json.loads(INDEX.read_text()), "Inventory")
    for name, pin in MODELS.items():
        state = verify_artifacts(name)
        require(state["revision"] == pin and state["status"] == "ok", "Provider")
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "inventory": digest(INDEX),
        "models": MODELS,
        "policy": POLICY,
        "prompts": PROMPTS,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "code_corpus.py",
                "code_transfer_score.py",
                "m4_weekly.py",
                "paired.py",
                "retrieval_diagnostic.py",
            )
        },
        "case_seconds": 600,
        "scope": "All 180 test queries, all 816 records. Text alone. Independent SHA-256 order of opaque corpus IDs for ties. Never execute code.",
        "protocol_note": "Discovery, preview and analyze all batches. PT/EN ask and CLI every 25 batches or queries starting with zero. Include external indexing and tokenization amortized over queries.",
        "methods": "Word BM25 full corpus. Jina code pooled over contiguous chunks of <=480 tokens with equal weight and L2 renormalization. RRF k=60 over average tied ranks. mMARCO reranks RRF top 16 on prefixes up to 240 tokens each. Final RRF over those positions. No labels or framework hints.",
        "metrics": "nDCG@10 primary and reciprocal rank on official IDs. Exact-text hit sensitivity separate. Cluster identical query texts. No generalization claim from one task.",
    }


def tokenizer(name):
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(root() / "models" / name / "snapshot/tokenizer.json"))
    tok.no_truncation()
    tok.no_padding()
    return tok


def chunks(tok, text, width):
    text = text.strip()
    while text:
        encoded = tok.encode(text)
        if len(encoded.ids) <= width:
            yield text
            break
        end = encoded.offsets[width - 4][1]
        part = text[:end].rstrip()
        while part and len(tok.encode(part).ids) > width:
            end -= 1
            part = text[:end].rstrip()
        require(bool(part) and end > 0, "Cannot segment")
        yield part
        text = text[end:].lstrip()


def check(out, cap):
    require(out["status"] == "ok", str(out.get("error", {}).get("code")))
    ex = out["execution"]
    require(
        out["evidence"]
        and out["result_evidence"][cap]
        and ex["steps_used"] == 1
        and not ex["generative_calls"],
        "Trace",
    )
    return out["result"]


async def invoke(session, cap, inputs, audit):
    req = {"capabilities": [cap], "inputs": inputs, "policy": POLICY}
    plan = await call(session, "preview", {"request": req})
    require(plan["status"] == "preview" and not plan["execution"]["steps"], "Plan")
    start = time.monotonic()
    out = await call(session, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    result = check(out, cap)
    if audit:
        for prompt in PROMPTS[cap]:
            other = await call(
                session,
                "ask",
                {
                    "instruction": prompt,
                    "inputs": inputs,
                    "policy": POLICY,
                    "presentation": "diagnostic",
                },
            )
            require(check(other, cap) == result, "Language parity")
        require(check(await asyncio.to_thread(cli, req), cap) == result, "CLI parity")
    ex = out["execution"]
    return result, {
        "audit": audit,
        "seconds": elapsed,
        "peak_kib": ex["peak_tree_rss_kib"],
        "loads": ex["models_loaded"],
    }


async def encode(session, items, role):
    codes = tokenizer("jina-code")
    parts = [(i, p) for i, t in enumerate(items) for p in chunks(codes, t, 480)]
    vectors = np.zeros((len(items), 768))
    costs = []
    representations = set()
    for i in range(0, len(parts), 16):
        batch = parts[i : i + 16]
        result, cost = await invoke(
            session,
            "embed_code",
            {"texts": [x for _, x in batch], "embedding_role": role},
            i % 400 == 0,
        )
        costs.append(cost)
        representations.add(result["representation_id"])
        for (j, _), v in zip(batch, result["vectors"], strict=True):
            require(len(v) == 768 and abs(math.hypot(*v) - 1) < 1e-4, "Norm")
            vectors[j] += v
    require(
        len(representations) == 1
        and MODELS["jina-code"] in next(iter(representations)),
        "Identity",
    )
    norms = np.linalg.norm(vectors, axis=1)
    require((norms > 0).all(), "Missing vectors")
    return vectors / norms[:, None], {
        "representation": next(iter(representations)),
        "chunks": len(parts),
        "calls": costs,
    }


def ranks(scores):
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    pos = np.zeros(len(scores))
    i = 0
    while i < len(scores):
        j = i + 1
        while j < len(scores) and scores[ranked[i]] == scores[ranked[j]]:
            j += 1
        pos[ranked[i:j]] = (i + 1 + j) / 2
        i = j
    return pos


async def query(session, tok, i, q, docs, semantic):
    start = time.monotonic()
    lexical_scores = lexical(q, docs)
    lex = ranks(lexical_scores)
    dense = ranks(semantic)
    fusion = 1 / (60 + lex) + 1 / (60 + dense)

    def order(values):
        return sorted(range(len(values)), key=lambda j: -values[j])

    base = order(fusion)
    ids = base[:16]
    texts = [q] + [docs[j] for j in ids]
    snippets = [next(chunks(tok, t, 240)) for t in texts]
    r, cost = await invoke(
        session, "rerank", {"query": snippets[0], "passages": snippets[1:]}, i % 25 == 0
    )
    require(sorted(h["index"] for h in r["ranking"]) == list(range(16)), "Permutation")
    logits = np.array(
        [h["score"] for h in sorted(r["ranking"], key=lambda h: h["index"])]
    )
    require(np.isfinite(logits).all(), "Scores")
    final = 1 / (60 + ranks(fusion[ids])) + 1 / (60 + ranks(logits))
    return {
        "bm25": order(lexical_scores),
        "jina": order(semantic),
        "rrf": base,
        "cross": [ids[j] for j in order(logits)] + base[16:],
        "consensus": [ids[j] for j in order(final)] + base[16:],
    }, {
        "cross": cost,
        "shortened": sum(s != t.strip() for s, t in zip(snippets, texts, strict=True)),
        "seconds": time.monotonic() - start,
    }


def corpus_ids(corpus):
    return sorted(
        corpus, key=lambda k: hashlib.sha256(("v1/R04/dl/" + k).encode()).digest()
    )


async def run(probe):
    start = time.monotonic()
    if probe:
        docs = ["def plus(x): return x + " + str(i) for i in range(16)]
        queries = {"synthetic": "def increment(a): return 1+a"}
    else:
        pin = receipt()
        WORK.mkdir()
        (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
        corpus, queries = load("corpus"), load("queries")
        docs = [corpus[k] for k in corpus_ids(corpus)]
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require(PROMPTS.keys() <= caps["contracts"].keys(), "Capabilities")
        tok = tokenizer("mmarco-minilm")
        d, doc_cost = await encode(session, docs, "passage")
        q, q_cost = await encode(session, list(queries.values()), "query")
        require(doc_cost["representation"] == q_cost["representation"], "Space")
        scores = q @ d.T
        setup = time.monotonic() - start
        if not probe:
            (WORK / "index.json").write_text(
                json.dumps({"docs": doc_cost, "queries": q_cost, "setup": setup})
            )
        for i, (key, value) in enumerate(queries.items()):
            rankings, cost = await query(session, tok, i, value, docs, scores[i])
            if not probe:
                require(
                    cost["seconds"] + setup / len(queries) <= pin["case_seconds"],
                    "Cost",
                )
                with (WORK / f"rank-{i}.json").open("x") as f:
                    json.dump([key, rankings, cost], f, allow_nan=False)
    if not probe:
        require(receipt() == pin, "Drift")
        hashes = {p.name: digest(p) for p in WORK.iterdir()}
        with (WORK / "seal.json").open("x") as f:
            json.dump(hashes, f, sort_keys=True)


if __name__ == "__main__":
    require(sys.argv[1:] in (["probe"], ["trial"]), "Mode")
    asyncio.run(run(sys.argv[1] == "probe"))
