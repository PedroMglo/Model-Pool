"""Cross-family startup diagnostics on previously authorized, local inputs."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from statistics import median
from unittest.mock import patch
from zipfile import ZipFile

import image_index
from check import HERE, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from provider_recovery import INPUTS
from worker_startup import ORDER, ROOT

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PDF = ROOT.parent / "bea/gdp.pdf"
MODELS = {"embed": "e5-small", "embed_image": "clip-int8"}
CAPS = ["embed", "embed_image", "read_page"]


async def run(home, i):
    network()
    verify()
    builds = json.loads((HERE / "results/worker-cost.json").read_text())
    require(fingerprint() == builds["runs"][i]["engine"], "Unexpected engine")
    (home / "models").mkdir()
    versions = {}
    for name in MODELS.values():
        (home / "models" / name).symlink_to(
            (HERE.parent / "artifacts/store/models" / name).resolve(strict=True)
        )
        status = verify_artifacts(name)
        require(status["status"] == "ok", "Weights")
        versions[name] = status["revision"]
    photo = home / "picture.jpg"
    filename, sha = image_index.population()[0]
    with ZipFile(image_index.coco.DATA / image_index.coco.IMAGES) as archive:
        photo.write_bytes(archive.read("val2017/" + filename))
    require(digest(photo) == sha, "Photo")
    rows = []
    async with connect({}, [str(home), str(HERE.parent)]) as client:
        for j in range(3):
            order = CAPS[j:] + CAPS[:j]
            for cap in order[::-1] if i >= 2 else order:
                req = {
                    "capabilities": [cap],
                    "inputs": INPUTS
                    if cap == "embed"
                    else {"page": 1}
                    if cap == "read_page"
                    else {},
                    "policy": image_index.POLICY,
                    "language": "en",
                }
                if cap == "read_page":
                    req["policy"] = {**req["policy"], "exclude": ["ocr"]}
                if cap != "embed":
                    req["file_ref"] = grant(PDF if cap == "read_page" else photo)[
                        "file_ref"
                    ]
                try:
                    plan = await client.tool("preview", request=req)
                    require(
                        plan["status"] == "preview" and not plan["execution"]["steps"],
                        "Preview",
                    )
                    start = time.monotonic()
                    r = await client.tool("analyze", request=req)
                    seconds = time.monotonic() - start
                    require(
                        req.get("file_ref", "absent_marker_4648") not in json.dumps(r),
                        "Token",
                    )
                finally:
                    if "file_ref" in req:
                        revoke(req["file_ref"])
                ex = r["execution"]
                require(
                    r["status"] == "ok"
                    and ex["steps"] == [cap]
                    and ex["models_loaded"] == int(cap in MODELS)
                    and ex["generative_calls"] == 0
                    and r["evidence"][0]["id"]
                    in r["result_evidence"]["visual" if cap == "embed_image" else cap]
                    and 0 < seconds <= 55
                    and 0 < ex["peak_tree_rss_kib"] <= 2048 * 1024,
                    "Run " + cap,
                )
                if cap in MODELS:
                    prov = r["operations"][0]["provenance"]
                    require(
                        prov["model"] == MODELS[cap]
                        and prov["revision"] == versions[MODELS[cap]],
                        "Provider",
                    )
                else:
                    require(
                        r["result"]["method"] == "pdfium_text"
                        and r["result"]["text"].strip(),
                        "Page",
                    )
                rows.append(
                    {"cap": cap, "result": seal(r["result"]), "ms": seconds * 1000}
                )
    return {
        "build": ORDER[i],
        "models": versions,
        "photo": sha,
        "pdf": digest(PDF),
        "text": seal(INPUTS),
        "rows": rows,
    }


def report():
    runs = [json.loads((ROOT / f"transfer-{i}.json").read_text()) for i in range(4)]
    require(
        [r["build"] for r in runs] == list(ORDER)
        and len(
            {seal([r[k] for k in ("models", "pdf", "photo", "text")]) for r in runs}
        )
        == 1,
        "Setup",
    )
    summary = {}
    for cap in CAPS:
        require(
            len({q["result"] for r in runs for q in r["rows"] if q["cap"] == cap}) == 1,
            "Parity " + cap,
        )
        summary[cap] = {}
        for build in set(ORDER):
            values = [
                q["ms"]
                for r in runs
                if r["build"] == build
                for q in r["rows"]
                if q["cap"] == cap
            ]
            require(len(values) == 6, "Sample")
            summary[cap][build] = median(values)
    return {
        "adapter": digest(Path(__file__)),
        "builds": digest(HERE / "results/worker-cost.json"),
        "scope": "Repeat latencies and exact result checks on three previously seen inputs, not new accuracy evidence.",
        "runs": runs,
        "median_ms": summary,
    }


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with (
            tempfile.TemporaryDirectory(dir=ROOT) as folder,
            patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
        ):
            result = asyncio.run(run(Path(folder), int(sys.argv[1])))
    else:
        result = report()
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
