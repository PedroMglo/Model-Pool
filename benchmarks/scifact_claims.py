"""R03 verification replay. Supplied evidence and autonomous retrieval stay separate."""

import asyncio
import hashlib
import json
import os
import tarfile
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, call, digest, require, server
from scifact import CONFIG, DATA, SPEC, checksum, load, read_batch, receipt
from scifact_score import bm25

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint

NLI = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
POLICY = {"max_seconds": 90, "max_threads": 1, "max_steps": 3, "max_mib": 3072}
JOBS = 3
CASE_SECONDS = 1200


def original():
    spec = SPEC["archives"]["data.tar.gz"]
    path = DATA / "data.tar.gz"
    require(digest(path) == spec["sha256"], "Original SciFact archive")
    with tarfile.open(path) as archive:

        def records(name):
            raw = archive.extractfile(name).read()
            require(hashlib.sha256(raw).hexdigest() == spec["members"][name], name)
            return list(map(json.loads, raw.splitlines()))

        corpus = records("data/corpus.jsonl")
        claims = records("data/claims_dev.jsonl")
    sentences = {
        (str(doc["doc_id"]), i): text
        for doc in corpus
        for i, text in enumerate(doc["abstract"])
    }
    require(len(corpus) == 5183 and len(claims) == 300, "Inventory")
    return sentences, {str(q["id"]): q for q in claims}


def evidence_sets(claim):
    return [
        [(doc, i) for i in item["sentences"]]
        for doc, items in sorted(claim["evidence"].items())
        for item in items
    ]


def request(variant, text, passages):
    inputs = {"claim": text}
    if variant == "contrast":
        inputs.update(query=text, passages=passages, evidence_mode="contrast")
    else:
        inputs["evidence"] = " ".join(passages)
    return {
        "request": {
            "schema_version": 1,
            "capabilities": ["verify_claim"],
            "language": "en",
            "policy": POLICY,
            "inputs": inputs,
        }
    }


async def process(jobs):
    async with server() as (session, version):
        info = await call(session, "capabilities", {})
        require({"verify_claim", "rerank"} <= set(info["contracts"]), "Missing role")
        for path, req in jobs:
            key = checksum(req)
            if path.exists():
                read_batch(path, key)
                continue
            start = time.monotonic()
            plan = await call(session, "preview", req)
            require(
                plan["status"] == "preview" and plan["execution"]["models_loaded"] == 0,
                "Preview",
            )
            response = await call(session, "analyze", req)
            elapsed = 1000 * (time.monotonic() - start)
            execution = response["execution"]
            require(
                execution["generative_calls"] == 0
                and execution["steps_used"] <= POLICY["max_steps"],
                "Budget",
            )
            for op in response.get("operations", []):
                expected = {"verify_claim": NLI, "rerank": CONFIG["rerank"]}[
                    op["capability"]
                ]
                require(
                    op["evidence_id"] and op["provenance"]["revision"] == expected,
                    "Model mismatch",
                )
            result = response.get("result") or {}
            row = {
                "input": key,
                "status": response["status"],
                "ms": elapsed,
                "rss_kib": execution["peak_tree_rss_kib"],
                "protocol": version,
                "steps": execution["steps"],
                "reason": response.get("error", {}).get("code"),
                "relation": result.get("relation"),
                "index": result.get("passage_index"),
            }
            require(
                row["status"] != "ok"
                or row["relation"] in ("entailment", "neutral", "contradiction"),
                "Empty verdict",
            )
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"sha256": checksum(row), "row": row}, allow_nan=False)
            )
            tmp.replace(path)


def worker(batch):
    models = root() / "models"
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "models").symlink_to(models.resolve(), target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=folder):
            require(fingerprint() == CONFIG["engine"], "Worker environment")
            asyncio.run(process(batch))


def run():
    start = time.monotonic()
    pin = {
        **receipt(),
        "adapter_claims": digest(Path(__file__)),
        "bm25": digest(HERE / "scifact_score.py"),
        "nli": NLI,
        "policy": POLICY,
        "workers": JOBS,
        "case_seconds": CASE_SECONDS,
    }
    folder = DATA / checksum(pin)
    folder.mkdir(exist_ok=True)
    (folder / "receipt.json").write_text(json.dumps(pin, indent=2))
    sentences, claims = original()
    texts = {k: c["claim"] for k, c in claims.items()}
    _, queries = load()
    # Do not use any relevance judgement, cited doc ID or rationale in the autonomous arms.
    ranks = bm25(sentences, texts)
    jobs = []
    locations = {}
    for i, (qid, text) in enumerate(texts.items()):
        supplied = evidence_sets(claims[qid])
        variants = {"single": ranks[qid][:1], "contrast": ranks[qid]}
        if supplied:
            variants["supplied"] = supplied[0]
        locations[qid] = variants
        for variant, ids in variants.items():
            jobs.append(
                (
                    folder / f"{i}-{variant}.json",
                    request(variant, text, [sentences[key] for key in ids]),
                )
            )
    setup_ms = 1000 * (time.monotonic() - start) / len(texts)
    print(folder, len(jobs), flush=True)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        # Keep each worker's mix of single and multi-step cases comparable.
        list(pool.map(worker, [jobs[i::JOBS] for i in range(JOBS)]))
    rows = {}
    for i, (qid, variants) in enumerate(locations.items()):
        rows[qid] = {}
        for name, ids in variants.items():
            req = request(name, texts[qid], [sentences[key] for key in ids])
            row = read_batch(folder / f"{i}-{name}.json", checksum(req))
            selected = ids
            if name == "contrast":
                selected = [ids[row["index"]]] if row["index"] is not None else []
            row["selected"] = selected
            rows[qid][name] = row
        require(
            setup_ms + sum(r["ms"] for r in rows[qid].values()) <= CASE_SECONDS * 1000,
            "Case budget",
        )
    path = folder / "predictions.json"
    path.write_text(
        json.dumps(
            {
                "receipt": pin,
                "rows": rows,
                "setup_ms_per_case": setup_ms,
                "shared_beir_ids": len(queries.keys() & texts.keys()),
                "shared_beir_texts": len(set(queries.values()) & set(texts.values())),
            },
            allow_nan=False,
        )
    )
    print(path, digest(path), flush=True)


if __name__ == "__main__":
    run()
