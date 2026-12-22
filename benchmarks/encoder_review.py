"""Development only. Paired, isolated MCP encoders on SciFact train and titles."""

import asyncio
import json
import os
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from check import HERE, LOCK, digest, require, verify
from scifact import CONFIG, DATA, FILES, SPEC, checksum, process, read_batch
from scifact_score import bm25, clusters, differences, metrics

from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

ARTIFACTS = HERE.parent / "artifacts"
STORES = {
    "e5-small": ARTIFACTS / "store",
    "paraphrase-minilm": ARTIFACTS / "benchmarks/research-store",
}
REVISIONS = {
    "e5-small": CONFIG["embed"],
    "paraphrase-minilm": "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
}
JOBS = 6
CASE_SECONDS = 1200


def load_train():
    verify()
    path = DATA / "scifact.zip"
    require(digest(path) == SPEC["archives"]["scifact.zip"]["sha256"], "Source archive")
    with ZipFile(path) as archive:
        titles = {
            r["_id"]: r["title"]
            for r in map(json.loads, archive.read("scifact/corpus.jsonl").splitlines())
        }
        queries = {
            r["_id"]: r["text"]
            for r in map(json.loads, archive.read("scifact/queries.jsonl").splitlines())
        }
        ids = {}
        for split in ("train", "test"):
            ids[split] = sorted(
                {
                    line.split("\t")[0]
                    for line in archive.read("scifact/qrels/" + split + ".tsv")
                    .decode()
                    .splitlines()[1:]
                }
            )
    require(
        len(titles) == 5183
        and all(t.strip() for t in titles.values())
        and len(ids["train"]) == 809
        and not set(ids["train"]) & set(ids["test"]),
        "Invalid split",
    )
    test_texts = {queries[q] for q in ids["test"]}
    return (
        titles,
        {q: queries[q] for q in ids["train"]},
        [q for q in ids["train"] if queries[q] in test_texts],
    )


def environment(name, folder):
    path = Path(folder) / "models"
    path.mkdir()
    (path / name).symlink_to(
        (STORES[name] / "models" / name).resolve(), target_is_directory=True
    )
    return patch.dict(
        os.environ,
        MODEL_POOL_HOME=folder,
        MODEL_POOL_MINILM_RESEARCH="1" if name == "paraphrase-minilm" else "0",
    )


def worker(args):
    name, pin, batch = args
    with (
        tempfile.TemporaryDirectory() as home,
        environment(name, home),
        patch.dict(CONFIG, embed=REVISIONS[name]),
    ):
        require(fingerprint() == pin, "Worker mismatch")
        asyncio.run(process(batch))


def jobs(folder, titles, queries):
    result = []
    for role, values in (
        ("query", list(queries.values())),
        ("passage", list(titles.values())),
    ):
        for i in range(0, len(values), 16):
            result.append(
                (
                    folder / f"{role}-{i}.json",
                    "embed",
                    {"embedding_role": role, "texts": values[i : i + 16]},
                )
            )
    return result


def rankings(folder, titles, queries):
    rows = []
    for path, cap, inputs in jobs(folder, titles, queries):
        key = checksum(
            {
                "request": {
                    "schema_version": 1,
                    "capabilities": [cap],
                    "inputs": inputs,
                    "policy": CONFIG["policy"],
                    "language": CONFIG["language"],
                }
            }
        )
        rows.append(read_batch(path, key))
    space = {r["output"]["representation"] for r in rows}
    require(len(space) == 1, "Mixed representations")
    vectors = np.array([v for r in rows for v in r["output"]["vectors"]])
    n = len(queries)
    require(
        vectors.shape == (n + len(titles), 384)
        and np.allclose(np.linalg.norm(vectors, axis=1), 1),
        "Vector contract",
    )
    scores = vectors[:n] @ vectors[n:].T
    ids = list(titles)
    ranks = {
        q: [ids[i] for i in np.argsort(-values, kind="stable")[:16]]
        for q, values in zip(queries, scores, strict=True)
    }
    times = np.array([r["ms"] for r in rows])
    return ranks, {
        "calls": len(rows),
        "representation": space.pop(),
        "total_ms": float(times.sum()),
        "p50_ms": float(np.median(times)),
        "p95_ms": float(np.quantile(times, 0.95)),
        "max_rss_kib": max(r["rss_kib"] for r in rows),
    }


def summarize(ranks, labels):
    scores = {
        name: np.asarray(
            [metrics(rank[q], rel) for q, rel in labels.items()], dtype=float
        )
        for name, rank in ranks.items()
    }
    groups = clusters(labels)
    return {
        "queries": len(labels),
        "groups": len(groups),
        "summary": {
            name: {
                "ndcg_at_10": float(v[:, 0].mean()),
                "recall_at_10": float(v[:, 1].mean()),
                "hits": int(v[:, 2].sum()),
            }
            for name, v in scores.items()
        },
        "minilm_minus_e5": differences(
            scores["e5-small"], scores["paraphrase-minilm"], groups
        ),
    }


def run():
    from tokenizers import Tokenizer

    start = time.monotonic()
    titles, queries, overlap = load_train()
    pins = {}
    for name, store in STORES.items():
        with tempfile.TemporaryDirectory() as home, environment(name, home):
            require(
                installed(candidate(name))["revision"] == REVISIONS[name]
                and verify_artifacts(name)["status"] == "ok",
                "Provider revision",
            )
            pins[name] = fingerprint()
            if name == "paraphrase-minilm":
                tok = Tokenizer.from_file(
                    str(store / "models" / name / "snapshot/tokenizer.json")
                )
                tok.no_truncation()
                tok.no_padding()
                require(
                    max(
                        len(tok.encode(t).ids)
                        for t in [*titles.values(), *queries.values()]
                    )
                    <= 128,
                    "A title or query needs explicit segmentation",
                )
    pin = {
        "lock": LOCK,
        "engines": pins,
        "revisions": REVISIONS,
        "inventory": digest(FILES),
        "adapter": digest(Path(__file__)),
        "loader": digest(HERE / "scifact.py"),
        "transport": digest(HERE / "check.py"),
        "scorer": digest(HERE / "scifact_score.py"),
        "policy": CONFIG["policy"],
        "workers": JOBS,
        "case_seconds": CASE_SECONDS,
        "split": "train",
        "query_sha256": checksum(queries),
        "titles_sha256": checksum(titles),
    }
    root = DATA / checksum(pin)
    root.mkdir(exist_ok=True)
    (root / "receipt.json").write_text(json.dumps(pin, indent=2))
    print(root, flush=True)
    batches = []
    for name in STORES:
        folder = root / name
        folder.mkdir(exist_ok=True)
        items = jobs(folder, titles, queries)
        for i in range(JOBS // 2):
            batches.append((name, pins[name], items[i :: JOBS // 2]))
    setup_ms = 1000 * (time.monotonic() - start)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(worker, batches))
    start = time.monotonic()
    ranks = {}
    costs = {}
    for name in STORES:
        ranks[name], costs[name] = rankings(root / name, titles, queries)
        require(REVISIONS[name] in costs[name]["representation"], "Stale index")
    require(len({c["representation"] for c in costs.values()}) == 2, "Reused space")
    ranks["bm25"] = bm25(titles, queries)
    path = root / "ranks.json"
    path.write_text(json.dumps(ranks))
    seal = digest(path)
    setup_ms += 1000 * (time.monotonic() - start)
    amortized_ms = (setup_ms + sum(c["total_ms"] for c in costs.values())) / len(
        queries
    )
    require(
        amortized_ms <= 1000 * CASE_SECONDS,
        "Case budget",
    )
    labels = {q: set() for q in queries}
    with ZipFile(DATA / "scifact.zip") as archive:
        for line in archive.read("scifact/qrels/train.tsv").decode().splitlines()[1:]:
            q, doc, rel = line.split("\t")
            require(int(rel) == 1 and doc in titles, "Invalid training judgement")
            labels[q].add(doc)
    report = {
        "receipt": pin,
        "documents": len(titles),
        "shared_test_texts": len(overlap),
        "costs": costs,
        "shared_setup_and_ranking_ms": setup_ms,
        "amortized_ms_per_case": amortized_ms,
        "ranks_sha256": seal,
        "train": summarize(ranks, labels),
        "without_shared_texts": summarize(
            ranks, {k: v for k, v in labels.items() if k not in overlap}
        ),
    }
    print(json.dumps(report, indent=2, allow_nan=False), flush=True)
    (root / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
