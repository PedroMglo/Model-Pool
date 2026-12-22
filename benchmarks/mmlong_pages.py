"""D03 shared page extraction via local MCP. No question or expected page in any request."""

import asyncio
import json
import math
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server
from mmlong_inventory import DATA, INDEX, inventory, objects

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 2048, "max_steps": 2}
JOBS = 2


def receipt():
    spec = inventory()
    require(spec == json.loads(INDEX.read_text()), "Inventory")
    pin = verify_artifacts("tesseract-fast")
    require(pin["status"] == "ok", "OCR")
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
        "ocr": pin["revision"],
        "binary": digest(Path(shutil.which("tesseract"))),
        "jobs": JOBS,
        "policy": POLICY,
        "language": "en",
        "pages_per_block": 30,
        "prompts": ["Lê a página 1", "Read page 1"],
        "parity": "first page of every tenth unique PDF by SHA256, ask PT/EN with inferred OCR language",
        "scope": "common preparation only, no scoring, one copy per content hash",
        "case_seconds": 1200,
        "preparation_seconds_per_question": 120,
        "questions": spec["questions"],
        "reading": "all pages, no recovery from failed reads, retain truncation and empty page failures",
    }


async def request(session, token, cap, page):
    req = {
        "capabilities": [cap],
        "file_ref": token,
        "inputs": {"page": page},
        "language": "en",
        "policy": POLICY,
    }
    plan = await call(session, "preview", {"request": req})
    require(plan["status"] == "preview" and not plan["execution"]["steps"], "preview")
    out = await call(session, "analyze", {"request": req})
    ex = out["execution"]
    require(not ex["generative_calls"], "generation")
    if out["status"] == "ok":
        require(ex["steps"] == [cap] and out["result_evidence"], "trace")
    return out


async def extract(session, path, ordinal, pin):
    begin = time.monotonic()
    token = grant(path)["file_ref"]
    try:
        count = await request(session, token, "count_pages", 1)
        require(
            count["status"] == "ok" and count["execution"]["models_loaded"] == 0,
            "count",
        )
        total = count["result"]["pages"]
        require(0 < total <= 100000, "Page bound")
    finally:
        revoke(token)
    pages = []
    parity = {}
    for start in range(1, total + 1, 30):
        token = grant(path, ttl=2400)["file_ref"]
        try:
            for n in range(start, min(total + 1, start + 30)):
                t = time.monotonic()
                out = await request(session, token, "read_page", n)
                elapsed = time.monotonic() - t
                result = out.get("result") or {}
                text = result.get("text", "")
                if out["status"] == "ok":
                    require(
                        result["page"] == n
                        and result["pages"] == total
                        and text.strip(),
                        "Coordinates",
                    )
                if n == 1 and ordinal % 10 == 0:
                    for lang, instruction in zip(
                        ("pt", "en"), pin["prompts"], strict=True
                    ):
                        other = await call(
                            session,
                            "ask",
                            {
                                "instruction": instruction,
                                "file_ref": token,
                                "policy": POLICY,
                            },
                        )
                        answer = (other.get("result") or {}).get("pages") or []
                        parity[lang] = bool(
                            text and answer and answer[0]["text"] == text
                        )
                pages.append(
                    {
                        "page": n,
                        "text": text,
                        "seconds": elapsed,
                        "peak": out["execution"].get("peak_tree_rss_kib"),
                        "truncated": result.get("truncated", False),
                        "method": result.get("method"),
                        "status": out["status"],
                        "error": (out.get("error") or {}).get("code"),
                    }
                )
        finally:
            revoke(token)
    return {
        "seconds": time.monotonic() - begin,
        "pages": pages,
        "count": total,
        "parity": parity,
    }


async def shard(todo, folder, pin):
    store = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        require(fingerprint() == pin["engine"], "Worker")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                {"count_pages", "read_page"} <= caps["contracts"].keys(), "Capabilities"
            )
            for i, (sha, paths) in todo:
                doc = await extract(session, paths[0], i, pin)
                with (folder / f"{sha}.json").open("x") as stream:
                    json.dump(doc, stream, sort_keys=True, allow_nan=False)


def worker(args):
    asyncio.run(shard(*args))


def run():
    start = time.monotonic()
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="pages-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    tasks = list(enumerate(sorted(objects().items())))
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(worker, [(tasks[i::JOBS], folder, pin) for i in range(JOBS)]))
    require(receipt() == pin, "Drift")
    hashes = {sha: digest(folder / f"{sha}.json") for _, (sha, _) in tasks}
    manifest = folder / "pages.json"
    manifest.write_text(json.dumps(hashes, sort_keys=True))
    rows = []
    costs = []
    audits = []
    counts = {}
    for sha, checksum in hashes.items():
        path = folder / f"{sha}.json"
        require(digest(path) == checksum, "Seal")
        doc = json.loads(path.read_text())
        require(doc["count"] == len(doc["pages"]), "Coverage")
        counts[sha] = doc["count"]
        rows.extend(doc["pages"])
        costs.append(doc["seconds"])
        if doc["parity"]:
            audits.append(doc["parity"])
    elapsed = sorted(r["seconds"] for r in rows)
    wall = time.monotonic() - start
    amortized = max(wall, sum(costs)) / pin["questions"]
    require(amortized < pin["preparation_seconds_per_question"], "Preparation")
    (DATA / f"{folder.name}.location").write_text(digest(manifest))
    return {
        "receipt": pin,
        "sealed": digest(manifest),
        "wall": wall,
        "amortized": amortized,
        "counts": counts,
        "pages": len(rows),
        "documents": len(counts),
        "statuses": Counter(r["status"] for r in rows),
        "methods": Counter(r["method"] for r in rows if r["method"]),
        "errors": Counter(r["error"] for r in rows if r["error"]),
        "truncated": sum(r["truncated"] for r in rows),
        "empty": sum(not r["text"] for r in rows),
        "parity": len(audits),
        "equal": {lang: sum(a[lang] for a in audits) for lang in ("pt", "en")},
        "peak_kib": max(r["peak"] or 0 for r in rows),
        "p50": elapsed[math.ceil(0.5 * len(rows)) - 1],
        "p95": elapsed[math.ceil(0.95 * len(rows)) - 1],
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
