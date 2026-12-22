"""D03 joint page retrieval. Never give the expected document or pages to a ranker."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server
from mmlong_inventory import DATA, INDEX, READER, TABLE, inventory

PAGES = HERE / "results/d03-pages.json"
POLICY = {"max_seconds": 90, "max_threads": 1, "max_mib": 3500, "max_steps": 3}
JOBS = 3


def read(path):
    return json.loads(path.read_text())


def load_pages():
    report = read(PAGES)
    require(
        report["receipt"]["inventory"] == digest(INDEX)
        and report["receipt"]["adapter"] == digest(HERE / "mmlong_pages.py"),
        "Pages",
    )
    (path,) = [
        p for p in DATA.glob("pages-*/pages.json") if digest(p) == report["sealed"]
    ]
    manifest = read(path)
    require(set(manifest) == set(read(INDEX)["pdf_sha256"]), "Incomplete corpus")
    pages = {}
    for key, sha in sorted(manifest.items()):
        source = path.parent / f"{key}.json"
        require(digest(source) == sha, "Page seal")
        rows = read(source)["pages"]
        require(len(rows) == report["counts"][key], "Length")
        for i, row in enumerate(rows, 1):
            require(row["page"] == i, "Page number")
            if row["text"].strip() and row["status"] == "ok":
                pages[f"{key}/{i}"] = row["text"]
    require(len(pages) + report["empty"] == report["pages"], "Missing")
    return pages


def questions():
    proc = subprocess.run(
        [str(READER), str(Path(__file__).resolve()), "questions"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    values = json.loads(proc.stdout)
    require(len(values) == 1091 and all(v.strip() for v in values), "Questions")
    return dict(enumerate(values))


@contextmanager
def research():
    from retrieval_diagnostic import PINS, ROOT

    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, MODEL_POOL_MINILM_RESEARCH="1"),
    ):
        models = Path(home) / "models"
        models.mkdir()
        for name in PINS:
            store = (
                "benchmarks/research-store" if name == "paraphrase-minilm" else "store"
            )
            (models / name).symlink_to(
                (ROOT / store / "models" / name).resolve(strict=True)
            )
        yield models


def freeze():
    from retrieval_diagnostic import PINS

    from model_pool_mcp.policy import fingerprint
    from model_pool_mcp.provision import verify_artifacts

    require(inventory() == read(INDEX), "Source")
    with research():
        for name, revision in PINS.items():
            status = verify_artifacts(name)
            require(
                status["status"] == "ok" and status["revision"] == revision, "Model"
            )
        engine = fingerprint()
    return {
        "lock": LOCK,
        "engine": engine,
        "pins": PINS,
        "inventory": digest(INDEX),
        "pages": digest(PAGES),
        "adapter": digest(Path(__file__)),
        "helpers": {
            name: digest(HERE / name)
            for name in (
                "check.py",
                "retrieval_diagnostic.py",
                "scifact_score.py",
                "olm_review.py",
                "scifact.py",
                "mmlong_score.py",
                "paired.py",
            )
        },
        "policy": POLICY,
        "workers": JOBS,
        "language": "en",
        "case_seconds": 1200,
        "prompts": ["Ordena as passagens por relevância", "Rank passages by relevance"],
        "parity": "every hundredth question from zero, cross-encoder ask PT/EN and CLI",
        "scope": "joint system. Full corpus BM25, first 16 pages. Each page represented by one query-dependent window.",
        "window": "max distinct query tokens shared, earliest tie, 360 characters, stride 270, capped at 128 MiniLM tokens",
        "variants": "always refuse, BM25 first, snippet BM25 first, E5 first, mMARCO first, cooperative first, unanimous first, consensus top three",
        "primary": "accept first only if unique cooperative and mMARCO leaders agree. Up to three when both rank in top three on that document.",
        "metrics": "macro set F1 on answerable, false answers on unanswerable, exact set precision on accepted with coverage",
        "coordinates": "content SHA256 + one-based page, retain invalid targets as unreachable, report separately",
    }


def select_window(text, query, tokenizer):
    from scifact_score import words

    terms = set(words(query))
    best = None
    for start in range(0, len(text), 270):
        value = text[start : start + 360].strip()
        if not value:
            continue
        encoded = tokenizer.encode(value)
        if len(encoded.ids) > 128:
            value = value[: encoded.offsets[126][1]].rstrip()
            while value and len(tokenizer.encode(value).ids) > 128:
                value = value[:-1].rstrip()
        score = len(terms.intersection(words(value)))
        if value and (best is None or score > best[0]):
            best = (score, value)
        if start + 360 >= len(text):
            break
    require(best is not None, "Empty candidate")
    return best[1]


def choices(pages, standard, cooperative):
    require(len(set(pages)) == len(pages) > 0, "Page IDs")
    variants = {
        "refuse": [],
        "bm25": pages[:1],
        "cross": [],
        "cooperative": [],
        "e5": [],
        "snippets": [],
        "unanimous": [],
        "consensus_three": [],
    }

    def leaders(hits):
        if (
            not hits
            or len(hits) > 1
            and math.isclose(hits[0]["score"], hits[1]["score"], rel_tol=1e-12)
        ):
            return []
        return [pages[hits[0]["index"]]]

    variants["cross"] = leaders(standard)
    variants["cooperative"] = leaders(cooperative)
    for name, key in (("e5-small", "e5"), ("bm25", "snippets")):
        variants[key] = [
            pages[h["index"]] for h in cooperative if h["ranks"].get(name) == 1
        ]
    if variants["cross"] and variants["cross"] == variants["cooperative"]:
        variants["unanimous"] = variants["cross"]
        prefix = variants["cross"][0].split("/")[0]
        shared = {h["index"] for h in cooperative[:3]}
        variants["consensus_three"] = [
            pages[h["index"]]
            for h in standard[:3]
            if h["index"] in shared and pages[h["index"]].split("/")[0] == prefix
        ]
    return variants


async def decide(session, pin, i, q, ids, passages):
    from olm_review import cli

    t = time.monotonic()
    hits = {}
    costs = {}
    parity = {}
    for mode in ("rerank", "cooperative"):
        inputs = {"query": q, "passages": passages, "retrieval_mode": mode}
        req = {
            "capabilities": ["rerank"],
            "language": "en",
            "policy": POLICY,
            "inputs": inputs,
        }
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview" and not plan["execution"]["steps"], "Preview"
        )
        start = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        result = out.get("result") or {}
        ranking = result.get("ranking", [])
        ex = out["execution"]
        require(
            not ex["generative_calls"] and ex["steps_used"] <= POLICY["max_steps"],
            "Budget",
        )
        if out["status"] == "ok":
            require(
                out["result_evidence"]["rerank"]
                and sorted(h["index"] for h in ranking) == list(range(len(ids))),
                "Ranking",
            )
        else:
            require(not ranking, "Unusable ranking")
        hits[mode] = ranking
        costs[mode] = {
            "seconds": elapsed,
            "status": out["status"],
            "error": (out.get("error") or {}).get("code"),
            "loads": ex["models_loaded"],
            "peak": ex.get("peak_tree_rss_kib"),
            "participants": result.get("participants", []),
            "skipped": result.get("skipped", {}),
        }
        if i % 100 == 0 and mode == "rerank":
            for lang, prompt in zip(("pt", "en"), pin["prompts"], strict=True):
                other = await call(
                    session,
                    "ask",
                    {"instruction": prompt, "inputs": inputs, "policy": POLICY},
                )
                parity[lang] = same_order(other, ranking)
            parity["cli"] = same_order(await asyncio.to_thread(cli, req), ranking)
    return {
        "question": i,
        "shortlist": ids,
        "predictions": choices(ids, hits["rerank"], hits["cooperative"]),
        "costs": costs,
        "parity": parity,
        "seconds": time.monotonic() - t,
    }


def same_order(out, ranking):
    return bool(
        ranking
        and [h["index"] for h in (out.get("result") or {}).get("ranking", [])]
        == [h["index"] for h in ranking]
    )


async def shard(todo, folder, pin):
    from model_pool_mcp.policy import fingerprint

    with research():
        require(fingerprint() == pin["engine"], "Worker")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                "Discovery",
            )
            for i, q, ids, passages in todo:
                data = await decide(session, pin, i, q, ids, passages)
                with (folder / f"query-{i}.json").open("x") as stream:
                    json.dump(data, stream, sort_keys=True, allow_nan=False)


def worker(args):
    asyncio.run(shard(*args))


def run():
    from scifact_score import bm25
    from tokenizers import Tokenizer

    start = time.monotonic()
    pin = freeze()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="rank-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    pages = load_pages()
    queries = questions()
    ranks = bm25(pages, queries)
    tasks = []
    with research() as models:
        tok = Tokenizer.from_file(
            str(models / "paraphrase-minilm/snapshot/tokenizer.json")
        )
        tok.no_truncation()
        tok.no_padding()
        for i, q in queries.items():
            ids = ranks[i]
            tasks.append(
                (i, q, ids, [select_window(pages[key], q, tok) for key in ids])
            )
    setup = time.monotonic() - start
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(worker, [(tasks[i::JOBS], folder, pin) for i in range(JOBS)]))
    require(freeze() == pin, "Drift")
    manifest = folder / "predictions.json"
    files = {f"query-{i}.json": digest(folder / f"query-{i}.json") for i in queries}
    manifest.write_text(json.dumps(files, sort_keys=True))
    return {
        "receipt": pin,
        "sealed": digest(manifest),
        "wall": time.monotonic() - start,
        "setup": setup,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        import pyarrow.parquet as pq

        require(sys.argv[1:] == ["questions"], "Selector")
        print(
            json.dumps(
                [
                    row["question"]
                    for row in pq.read_table(TABLE, columns=["question"]).to_pylist()
                ]
            )
        )
    else:
        print(json.dumps(run(), indent=2, allow_nan=False))
