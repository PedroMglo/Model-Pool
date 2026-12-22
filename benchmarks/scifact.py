"""R03. Keep vector indexes and detailed ranks private. Use the pinned 0.5.1 wheel."""

import asyncio
import hashlib
import json
import os
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from check import HERE, LOCK, call, digest, require, server, verify

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint

DATA = HERE.parent / "artifacts/benchmarks/v1/R03"
FILES = HERE / "scifact-files.json"
SPEC = json.loads(FILES.read_text())
CONFIG = SPEC["retrieval"]
JOBS = CONFIG["workers"]


def checksum(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def receipt():
    verify()
    require(
        SPEC["lock"] == LOCK and fingerprint() == CONFIG["engine"],
        "Use pinned environment",
    )
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "inventory": digest(FILES),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
    }


def load():
    spec = SPEC["archives"]["scifact.zip"]
    path = DATA / "scifact.zip"
    require(digest(path) == spec["sha256"], "BEIR archive")
    with ZipFile(path) as archive:

        def lines(name):
            raw = archive.read("scifact/" + name)
            require(
                hashlib.sha256(raw).hexdigest() == spec["members"]["scifact/" + name],
                name,
            )
            return raw.decode().splitlines()

        corpus = {
            r["_id"]: (r["title"] + " " + r["text"]).strip()
            for r in map(json.loads, lines("corpus.jsonl"))
        }
        selected = {line.split("\t", 1)[0] for line in lines("qrels/test.tsv")[1:]}
        queries = {
            r["_id"]: r["text"]
            for r in map(json.loads, lines("queries.jsonl"))
            if r["_id"] in selected
        }
    require(
        len(corpus) == 5183 and set(queries) == selected and len(queries) == 300,
        "BEIR inventory",
    )
    return corpus, queries


def segments(corpus):
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(
        str(root() / "models/e5-small/snapshot/onnx/tokenizer.json")
    )
    tok.no_truncation()
    tok.no_padding()
    rows = []
    for doc, text in corpus.items():
        start = 0
        while start < len(text):
            segment = text[start:]
            for width in (360, 320, 256, 192, 128):
                ids = tok.encode("passage: " + segment)
                if len(ids.ids) <= 360:
                    break
                segment = segment[
                    : ids.offsets[width - 2][1] - len("passage: ")
                ].rstrip()
            require(
                segment and len(tok.encode("passage: " + segment).ids) <= 360,
                "Chunk limit",
            )
            rows.append((doc, start, segment))
            start += len(segment)
    return rows


async def process(batch):
    async with server() as (session, version):
        info = await call(session, "capabilities", {})
        for path, cap, inputs in batch:
            require(cap in info["contracts"], cap)
            request = {
                "request": {
                    "schema_version": 1,
                    "capabilities": [cap],
                    "inputs": inputs,
                    "policy": CONFIG["policy"],
                    "language": CONFIG["language"],
                }
            }
            key = checksum(request)
            if path.exists():
                read_batch(path, key)
                continue
            start = time.monotonic()
            plan = await call(session, "preview", request)
            require(
                plan["status"] == "preview"
                and plan["execution"]["models_loaded"] == 0
                and cap in {n["capability"] for n in plan["planning"]["graph"]},
                "Preview",
            )
            response = await call(session, "analyze", request)
            elapsed = 1000 * (time.monotonic() - start)
            execution = response["execution"]
            require(
                response["status"] == "ok"
                and execution["steps"] == [cap]
                and execution["generative_calls"] == 0
                and execution["models_loaded"] == 1,
                str(response.get("error", {}).get("code", "Invalid execution")),
            )
            op = response["operations"][0]
            require(
                op["evidence_id"] and op["provenance"]["revision"] == CONFIG[cap],
                "Provider changed",
            )
            result = op["result"]
            if cap == "embed":
                output = {
                    "representation": result["representation_id"],
                    "vectors": result["vectors"],
                }
                require(
                    len(output["vectors"]) == len(inputs["texts"]), "Missing vectors"
                )
            else:
                output = {"order": [r["index"] for r in result["ranking"]]}
                require(
                    sorted(output["order"]) == list(range(len(inputs["passages"]))),
                    "Ranking",
                )
            row = {
                "input": key,
                "output": output,
                "ms": elapsed,
                "rss_kib": execution["peak_tree_rss_kib"],
                "protocol": version,
                "capability": cap,
            }
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"sha256": checksum(row), "row": row}, allow_nan=False)
            )
            tmp.replace(path)


def read_batch(path, key):
    saved = json.loads(path.read_text())
    row = saved["row"]
    require(checksum(row) == saved["sha256"] and row["input"] == key, "Stale result")
    return row


def worker(batch):
    models = root() / "models"
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "models").symlink_to(models.resolve(), target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=folder):
            require(fingerprint() == CONFIG["engine"], "Worker environment")
            asyncio.run(process(batch))


def submit(jobs):
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(worker, [jobs[i::JOBS] for i in range(JOBS)]))
    rows = []
    for path, cap, inputs in jobs:
        request = {
            "request": {
                "schema_version": 1,
                "capabilities": [cap],
                "inputs": inputs,
                "policy": CONFIG["policy"],
                "language": CONFIG["language"],
            }
        }
        rows.append(read_batch(path, checksum(request)))
    return rows


def run():
    start = time.monotonic()
    pin = receipt()
    folder = DATA / checksum(pin)
    folder.mkdir(exist_ok=True)
    (folder / "receipt.json").write_text(json.dumps(pin, indent=2))
    corpus, queries = load()
    chunks = segments(corpus)
    jobs = []
    for role, texts in (
        ("query", list(queries.values())),
        ("passage", [v[2] for v in chunks]),
    ):
        for i in range(0, len(texts), 16):
            jobs.append(
                (
                    folder / f"{role}-{i}.json",
                    "embed",
                    {"embedding_role": role, "texts": texts[i : i + 16]},
                )
            )
    setup = time.monotonic() - start
    print(folder, len(chunks), len(jobs), flush=True)
    rows = submit(jobs)
    start = time.monotonic()
    representations = {r["output"]["representation"] for r in rows}
    require(len(representations) == 1, "Mixed representations")
    vectors = np.array([v for r in rows for v in r["output"]["vectors"]])
    require(
        vectors.shape == (len(queries) + len(chunks), 384)
        and np.isfinite(vectors).all(),
        "Shape",
    )
    scores = vectors[: len(queries)] @ vectors[len(queries) :].T
    ranks = {}
    reranks = []
    for (qid, text), score in zip(queries.items(), scores, strict=True):
        best = {}
        for i in np.argsort(-score, kind="stable"):
            doc, _, passage = chunks[i]
            best.setdefault(doc, passage)
            if len(best) == 16:
                break
        ranks[qid] = {"e5": list(best)}
        reranks.append(
            (
                folder / f"rank-{len(reranks)}.json",
                "rerank",
                {"query": text, "passages": list(best.values())},
            )
        )
    setup += time.monotonic() - start
    print("index complete", flush=True)
    rankings = submit(reranks)
    shared = (1000 * setup + sum(r["ms"] for r in rows)) / len(queries)
    for result, rank in zip(ranks.values(), rankings, strict=True):
        require(shared + rank["ms"] <= CONFIG["case_seconds"] * 1000, "Case budget")
        result["reranked"] = [result["e5"][i] for i in rank["output"]["order"]]
    report = {
        "receipt": pin,
        "ranks": ranks,
        "representation": representations.pop(),
        "passages": len(chunks),
        "shared_ms": shared,
        "costs": {
            cap: [{k: r[k] for k in ("ms", "rss_kib", "protocol")} for r in batch]
            for cap, batch in (("embed", rows), ("rerank", rankings))
        },
    }
    path = folder / "predictions.json"
    path.write_text(json.dumps(report, allow_nan=False))
    print(path, digest(path), flush=True)


if __name__ == "__main__":
    run()
