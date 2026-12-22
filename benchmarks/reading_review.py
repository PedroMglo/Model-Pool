"""New local consumer rehearsal on real project documentation. No external service."""

import asyncio
import itertools
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, digest, require, server

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

sys.path.insert(0, str(HERE.parent / "examples"))
from offline_reading import plan_pack

QUOTA = 49152


def oracle(weights, values, capacity):
    best = 0
    for selection in itertools.product((False, True), repeat=len(weights)):
        if sum(itertools.compress(weights, selection)) <= capacity:
            best = max(best, sum(itertools.compress(values, selection)))
    return best


async def run():
    start = time.monotonic()
    files = sorted((HERE.parent / "docs").glob("*.md"))
    require(0 < len(files) <= 20, "Bound exhaustive audit")
    checksums = {p.name: digest(p) for p in files}
    weights = [p.stat().st_size for p in files]
    values = [len(re.findall(r"\S+", p.read_text())) for p in files]
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(
            os.environ,
            MODEL_POOL_HOME=home,
            MODEL_POOL_CONSUMER="reader",
            MODEL_POOL_EXCLUDE="embed,rerank,transcribe,ocr",
            MODEL_POOL_MAX_STEPS="2",
        ),
    ):
        engine = fingerprint()
        async with server() as (session, protocol):
            docs = []
            try:
                for p, size in zip(files, weights, strict=True):
                    docs.append({"bytes": size, "file_ref": grant(p)["file_ref"]})
                plan = await plan_pack(session, docs, QUOTA)
                require(
                    not any(doc["file_ref"] in json.dumps(plan) for doc in docs),
                    "Leaked grant",
                )
                require(
                    all(digest(p) == checksums[p.name] for p in files), "Source changed"
                )
                optimum = oracle(weights, values, QUOTA)
                require(
                    sum(values[i] for i in plan["selected"])
                    == plan["words"]
                    == optimum,
                    "Optimality",
                )
                require(
                    plan["bytes"] == sum(weights[i] for i in plan["selected"]) <= QUOTA,
                    "Budget",
                )
                revoke(docs[0]["file_ref"])
                try:
                    await plan_pack(session, docs, QUOTA)
                except RuntimeError as exc:
                    require(str(exc) == "invalid_reference", "Revocation")
                else:
                    raise RuntimeError("Unexpected reuse")
            finally:
                for doc in docs:
                    revoke(doc["file_ref"])
        require(engine == fingerprint(), "Changed engine")
    return {
        "scope": "local rehearsal, no final holdout",
        "consumer": digest(HERE.parent / "examples/offline_reading.py"),
        "evaluator": digest(Path(__file__)),
        "engine": engine,
        "protocol": protocol,
        "documents": checksums,
        "quota": QUOTA,
        "combinations": 2 ** len(files),
        "optimal_words": optimum,
        "plan": plan,
        "revoked": "invalid_reference",
        "seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
