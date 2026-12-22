"""M02. Detection through the local MCP. All validation images, no class hints."""

import asyncio
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, call, digest, require, server
from coco_inventory import DATA, IMAGES, INDEX, inventory
from olm_review import cli

POLICY = {"max_seconds": 90, "max_threads": 1, "max_mib": 2048, "max_steps": 1}
JOBS = 2
PROMPTS = {
    "pt": "Identifica os objetos na imagem.",
    "en": "Identify objects in the image.",
}


def freeze():
    from model_pool_mcp.policy import fingerprint
    from model_pool_mcp.provision import verify_artifacts

    require(inventory() == json.loads(INDEX.read_text()), "Inventory")
    weights = verify_artifacts("yolos-int8")
    require(weights["status"] == "ok", "Detector")
    return {
        "protocol": LOCK,
        "inventory": digest(INDEX),
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "model": weights["revision"],
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "olm_review.py", "paired.py", "coco_score.py")
        },
        "policy": POLICY,
        "workers": JOBS,
        "case_seconds": 500,
        "prompts": PROMPTS,
        "scope": "All 5000 validation images. preview and analyze. Every 100th by filename also via ask PT/EN and CLI.",
        "scoring": "Micro F1 at score and IoU >= 0.5. Descending score then output order, best available IoU in class then smallest ID. Count crowd boxes once. No clipping. Annotated area for references, predicted box area for unmatched predictions, thresholds 32^2 and 96^2. Empty outputs and errors predict no boxes.",
    }


def extract(out):
    ex = out["execution"]
    require(
        not ex["generative_calls"] and ex["models_loaded"] in (None, 0, 1), "Execution"
    )
    ok = out["status"] == "ok"
    result = out.get("result") or {}
    objects = result.get("objects") or []
    if ok:
        require(
            objects and ex["steps"] == ["detect_objects"] and ex["models_loaded"] == 1,
            "Detector",
        )
        for r in objects:
            require(
                0.5 <= r["score"] <= 1
                and len(r["cxcywh"]) == 4
                and all(math.isfinite(x) and 0 <= x <= 1 for x in r["cxcywh"]),
                "Coordinates",
            )
    else:
        require(not objects, "Unexpected partial")
    return objects


async def process(session, path, audit, pin):
    from model_pool_mcp.references import grant, revoke

    start = time.monotonic()
    token = grant(path, ttl=pin["case_seconds"])["file_ref"]
    try:
        req = {
            "inputs": {},
            "capabilities": ["detect_objects"],
            "file_ref": token,
            "policy": POLICY,
        }
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["steps"] == ["detect_objects"],
            "Preview",
        )
        begin = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        elapsed = time.monotonic() - begin
        objects = extract(out)
        if objects:
            require(out["result_evidence"] and out["evidence"], "Trace")
            src = out["operations"][0]["provenance"]
            require(
                src["model"] == "yolos-int8" and src["revision"] == pin["model"],
                "Provider",
            )
        parity = {}
        if audit:
            for lang, prompt in PROMPTS.items():
                other = await call(
                    session,
                    "ask",
                    {
                        "instruction": prompt,
                        "file_ref": token,
                        "policy": POLICY,
                        "presentation": "diagnostic",
                    },
                )
                parity[lang] = (
                    extract(other) == objects and other["status"] == out["status"]
                )
            other = await asyncio.to_thread(cli, req)
            parity["cli"] = (
                extract(other) == objects and other["status"] == out["status"]
            )
        cost = time.monotonic() - start
        require(cost < pin["case_seconds"], "Cost")
        return {
            "status": out["status"],
            "error": (out.get("error") or {}).get("code"),
            "objects": objects,
            "traced": bool(objects),
            "loads": out["execution"]["models_loaded"],
            "seconds": elapsed,
            "case_seconds": cost,
            "peak": out["execution"].get("peak_tree_rss_kib"),
            "parity": parity,
        }
    finally:
        revoke(token)


async def shard(todo, folder, pin):
    from model_pool_mcp.catalog import root
    from model_pool_mcp.policy import fingerprint

    base = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        models = Path(home) / "models"
        models.mkdir()
        (models / "yolos-int8").symlink_to(
            (base / "models/yolos-int8").resolve(strict=True)
        )
        require(fingerprint() == pin["engine"], "Store")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("detect_objects" in caps["contracts"], "Discovery")
            with ZipFile(DATA / IMAGES) as archive:
                path = Path(home) / "input.jpg"
                for i, (name, meta) in todo:
                    data = archive.read("val2017/" + name)
                    require(hashlib.sha256(data).hexdigest() == meta["sha256"], "Input")
                    path.write_bytes(data)
                    row = await process(session, path, i % 100 == 0, pin)
                    with (folder / (name + ".json")).open("x") as f:
                        json.dump(row, f, allow_nan=False)


def execute(args):
    asyncio.run(shard(*args))


def carry_forward(folder, items, pin):
    """Keep initial shards intact. Each worker stopped once before writing a row."""
    first = DATA / "detect-furdcokm"
    original = json.loads((first / "freeze.json").read_text())
    old = dict(
        pin,
        adapter=digest(DATA / "original_detect.py"),
        helpers={**pin["helpers"], "coco_score.py": digest(DATA / "original_score.py")},
    )
    require(
        original == old and not (first / "predictions.json").exists(), "Different run"
    )
    stops = [370, 113]
    saved = {
        name: digest(first / (name + ".json"))
        for i, (name, _) in items
        if i < stops[i % JOBS]
    }
    require(
        len(saved) == len(list(first.glob("*.jpg.json"))) == 241, "Unexpected prefix"
    )
    for name, sha in saved.items():
        target = folder / (name + ".json")
        target.write_bytes((first / target.name).read_bytes())
        require(digest(target) == sha, "Carry forward")
    for i in stops:
        target = folder / (items[i][1][0] + ".json")
        with target.open("x") as stream:
            json.dump(
                {
                    "status": "adapter_error",
                    "error": "unknown_loads",
                    "objects": [],
                    "loads": None,
                    "traced": False,
                    "seconds": None,
                    "case_seconds": None,
                    "peak": None,
                    "parity": {},
                },
                stream,
            )
    return {
        "original": original,
        "log": digest(DATA / "first.log"),
        "stopped_indices": stops,
        "preserved": len(saved),
        "prefix": hashlib.sha256(
            json.dumps(saved, sort_keys=True).encode()
        ).hexdigest(),
    }


def run(resume=False):
    pin = freeze()
    items = list(enumerate(sorted(json.loads(INDEX.read_text())["entries"].items())))
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="detect-"))
    print(folder.name, file=sys.stderr, flush=True)
    jobs = [items[i::JOBS] for i in range(JOBS)]
    if resume:
        pin["recovery"] = carry_forward(folder, items, pin)
        jobs = [
            [item for item in job if item[0] > stop]
            for job, stop in zip(jobs, pin["recovery"]["stopped_indices"], strict=True)
        ]
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(execute, [(job, folder, pin) for job in jobs]))
    require(freeze() == {k: v for k, v in pin.items() if k != "recovery"}, "Drift")
    seal = folder / "predictions.json"
    seal.write_text(
        json.dumps(
            {key: digest(folder / (key + ".json")) for _, (key, _) in items},
            sort_keys=True,
        )
    )
    return {
        "receipt": pin,
        "sealed": digest(seal),
        "seconds_since_start_or_resume": time.monotonic() - start,
    }


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--resume-initial"]), "Arguments")
    print(json.dumps(run(bool(sys.argv[1:])), indent=2))
