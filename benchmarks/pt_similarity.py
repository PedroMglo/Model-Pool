"""Separate PT-PT similarity transfer. No ASSIN records, tuning or promotion."""

import asyncio
import json
import math
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from m4_weekly import cli
from retrieval_diagnostic import PINS, ROOT

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

DATA = ROOT / "benchmarks/extraglue"
SOURCE = "https://huggingface.co/datasets/PORTULAN/extraglue/tree/d3d7ee103cc4961d735ad0e4b403b5718498fd43"
FILES = {
    "README.md": "ca9ea2f5785a891d1c7dffc1d49ed341d2ce28329941b4141e4c9964e280848e",
    "data/stsb_pt-PT/train.jsonl": "c0285c114d7aca87bcc505ae42ea9221c759cea1536b7b04674670e196e0b043",
    "data/stsb_pt-PT/validation.jsonl": "d5f4c2f47244bde1050279fc8e1c49c76861a1bf34bef78c097fe78aab782dd9",
}
MODELS = {"e5-small": "store", "paraphrase-minilm": "benchmarks/research-store"}
LIMITS = {"max_seconds": 60, "max_mib": 3500, "max_threads": 2, "max_steps": 1}
PROMPTS = ["Cria embeddings para os textos", "Create embeddings for these texts"]


def rows(split, labels=False):
    path = DATA / f"data/stsb_pt-PT/{split}.jsonl"
    with path.open() as stream:
        for i, row in enumerate(map(json.loads, stream)):
            require(row["idx"] == i, "Identity")
            if labels:
                yield row["label"]
            else:
                yield row["sentence1"], row["sentence2"]


def words(s):
    return tuple(re.findall(r"[^\W_]+", s.casefold()))


def jaccard(a, b):
    x, y = set(words(a)), set(words(b))
    require(x or y, "Empty tokens")
    return len(x & y) / len(x | y)


def components(train, validation):
    """Keep connected pairs together even if joined by a training example."""
    parent = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in train + validation:
        x, y = root(words(a)), root(words(b))
        parent[max(x, y)] = min(x, y)
    shared = {root(words(a)) for a, _ in train}
    groups = {}
    return [
        (groups.setdefault(k, len(groups)), k in shared)
        for a, _ in validation
        for k in [root(words(a))]
    ]


def pin():
    verify()
    require(all(digest(DATA / f) == h for f, h in FILES.items()), "Files")
    return {
        "source": SOURCE,
        "license": "MIT",
        "files": FILES,
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "retrieval_diagnostic.py",
                "m4_weekly.py",
                "pt_similarity_score.py",
            )
        },
        "scope": "Supplement only. Machine-translated validation, all 1500 pairs. Also exclude components sharing any normalized sentence with 5749 training pairs. No training or threshold fitting.",
        "models": {m: PINS[m] for m in MODELS},
        "policy": LIMITS,
        "prompts": PROMPTS,
        "case_seconds": 600,
        "interfaces": "preview and analyze per <=8 pairs. PT, EN and CLI on every 25th batch starting at zero.",
        "comparison": "Cosine in each representation, query role for both sentences. Word Jaccard. Joint evaluator averages within-method percentile ranks, all combinations. Pearson primary, Spearman secondary. Bootstrap connected components, 2000 draws seed 20261218, fixed predicted scores. No causal inference or model training independence claim.",
    }


def check(out, name, size):
    require(out["status"] == "ok", str(out.get("error", {}).get("code")))
    ex = out["execution"]
    require(
        out["evidence"]
        and out["result_evidence"]["embed"]
        and ex["steps_used"] == 1
        and not ex["generative_calls"],
        "Trace",
    )
    r = out["result"]
    require(
        PINS[name] in r["representation_id"]
        and r["role"] == "query"
        and len(r["vectors"]) == size,
        "Model",
    )
    for v in r["vectors"]:
        require(len(v) == 384 and abs(math.hypot(*v) - 1) < 1e-4, "Norm")
    return r


async def batch(client, name, pairs, audit):
    texts = [s for pair in pairs for s in pair]
    inputs = {"texts": texts, "embedding_role": "query"}
    req = {"capabilities": ["embed"], "inputs": inputs, "policy": LIMITS}
    plan = await call(client, "preview", {"request": req})
    require(plan["status"] == "preview" and not plan["execution"]["steps"], "Preview")
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    cost = time.monotonic() - start
    r = check(out, name, len(texts))
    vectors = r["vectors"]
    scores = [
        math.fsum(x * y for x, y in zip(a, b, strict=True))
        for a, b in zip(vectors[::2], vectors[1::2], strict=True)
    ]
    if audit:
        for prompt in PROMPTS:
            other = await call(
                client,
                "ask",
                {"instruction": prompt, "inputs": inputs, "policy": LIMITS},
            )
            require(check(other, name, len(texts)) == r, "Ask parity")
        require(
            check(await asyncio.to_thread(cli, req), name, len(texts)) == r,
            "CLI parity",
        )
    return {
        "scores": scores,
        "audit": audit,
        "seconds": cost,
        "representation": r["representation_id"],
        "peak_kib": out["execution"]["peak_tree_rss_kib"],
        "loads": out["execution"]["models_loaded"],
    }


async def run(probe=False):
    if not probe:
        start = time.monotonic()
        frozen = pin()
        pairs = list(rows("validation"))
        require(len(pairs) == 1500, "Scope")
        dest = DATA / "trial"
        dest.mkdir()
        (dest / "freeze.json").write_text(json.dumps(frozen, sort_keys=True))
    else:
        pairs = [
            ("Hoje faz sol", "Está um dia solarengo"),
            ("O gato dorme", "Chegou o comboio"),
        ] * 4
    costs = [0.0] * math.ceil(len(pairs) / 8)
    for name, store in MODELS.items():
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(
                os.environ, MODEL_POOL_HOME=home, MODEL_POOL_MINILM_RESEARCH="1"
            ),
        ):
            models = Path(home) / "models"
            models.mkdir()
            (models / name).symlink_to(
                (ROOT / store / "models" / name).resolve(strict=True)
            )
            state = verify_artifacts(name)
            require(
                state["revision"] == PINS[name] and state["status"] == "ok", "Weights"
            )
            code = fingerprint()
            if not probe:
                (dest / (name + ".engine")).write_text(code)
            async with server() as (client, _):
                caps = await call(client, "capabilities", {})
                require("embed" in caps["contracts"], "Discovery")
                for i in range(len(costs)):
                    begin = time.monotonic()
                    r = await batch(client, name, pairs[8 * i : 8 * i + 8], i % 25 == 0)
                    costs[i] += time.monotonic() - begin
                    if probe:
                        print(name, len(r["scores"]), r["audit"])
                    else:
                        require(costs[i] < frozen["case_seconds"], "Deadline")
                        with (dest / f"{name}-{i:03}.json").open("x") as f:
                            json.dump(r, f, allow_nan=False)
            require(fingerprint() == code, "Drift")
    if probe:
        return
    require(pin() == frozen, "Protocol drift")
    seal = {p.name: digest(p) for p in dest.iterdir()}
    with (dest / "seal.json").open("x") as f:
        json.dump(
            {
                "files": seal,
                "seconds": time.monotonic() - start,
                "case_max": max(costs),
            },
            f,
            sort_keys=True,
        )


if __name__ == "__main__":
    require(sys.argv[1:] in (["probe"], ["trial"]), "Mode")
    asyncio.run(run(sys.argv[1] == "probe"))
