"""Local image-to-image retrieval. Seal vectors and detections before scoring."""

import asyncio
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import coco_inventory as coco
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "image-index-plan.json"
WORK = coco.DATA / "image-index"
POLICY = {"max_seconds": 55, "max_mib": 2048, "max_steps": 1, "max_threads": 1}
MODELS = {"embed_image": "clip-int8", "detect_objects": "yolos-int8"}
PROMPTS = {
    "embed_image": ['Pesquisa visual "a photograph"', 'Visual search "a photograph"'],
    "detect_objects": [
        "Identifica os objetos na imagem.",
        "Identify objects in the image.",
    ],
}
MARK = "private_image_demo_912"
SIZE = 256


def population():
    index = json.loads(coco.INDEX.read_text())
    require(
        index["protocol"] == LOCK
        and index["unique"] == 5000
        and index["licenses"]["4"]["url"]
        == "http://creativecommons.org/licenses/by/2.0/",
        "Image licenses",
    )
    candidates = [
        (k, v["sha256"]) for k, v in index["entries"].items() if v["license"] == 4
    ]
    require(len(candidates) == 857, "Population")
    return sorted(candidates, key=lambda item: item[1])[:SIZE]


def plan():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "image-index", "Consumer")
    versions = {}
    for model in MODELS.values():
        status = verify_artifacts(model)
        require(status["status"] == "ok", "Weights")
        versions[model] = status["revision"]
    return {
        "protocol": LOCK,
        "dataset": digest(coco.INDEX),
        "partition": seal(population()),
        "engine": fingerprint(),
        "isolation": network(),
        "models": versions,
        "prompts": PROMPTS,
        "policy": POLICY,
        "case_seconds": 500,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "image_index.py",
                "image_index_score.py",
                "coco_inventory.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "olm_review.py",
            )
        },
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "population": SIZE,
        "eligible": 857,
        "license": 4,
        "scope": "Replay of COCO 2017 validation images with license 4. First 256 distinct images by ascending original JPEG SHA256. One query per image against all others. No captions or target classes supplied. New retrieval objective on previously evaluated detection inputs. No training or independent replication.",
        "method": "Primary mean nDCG@10, linear gain Jaccard of distinct annotated class sets, crowds included. Report queries with zero ideal gain separately and as zero in the full mean. Secondary top-one class overlap and Jaccard, also recompute without person. Compare hash order, CLIP cosine, Jaccard of predicted labels, equal-weight reciprocal rank fusion with constant 60, and CLIP with object Jaccard reranking among the first ten. Positive object overlaps only, no object matches leave CLIP order unchanged. Break ties by image hash, within top ten preserve CLIP order on ties. Charge each call once. Consumer computes ranks and metrics.",
        "audit": "Single stdio client, fresh grants and revocations, preview every request, alternate specialist order. Every 64th beginning at zero also check exclusion and PT/EN ask and CLI. CLIP comparison uses only image vector and representation identity. No credit for missing outputs. Freeze all descriptors before opening class annotations.",
    }


def extract(out, cap, pin):
    run = out["execution"]
    require(
        not run["generative_calls"]
        and run["models_loaded"] in (0, 1)
        and (run.get("peak_tree_rss_kib") or 0) <= POLICY["max_mib"] * 1024,
        "Resource limits",
    )
    if out["status"] != "ok":
        require(not out.get("result"), "Partial result")
        return {"error": out["error"]["code"]}
    r = out["result"]
    prov = out["operations"][0]["provenance"]
    model = MODELS[cap]
    require(
        run["steps"] == [cap]
        and run["models_loaded"] == 1
        and run["steps_used"] == 1
        and out["evidence"]
        and out["result_evidence"]
        and prov["model"] == model
        and prov["revision"] == pin["models"][model],
        "Provenance",
    )
    if cap == "embed_image":
        vector = r["vector"]
        require(
            len(vector) == r["dimension"] == 512
            and abs(math.fsum(v * v for v in vector) - 1) < 1e-5
            and pin["models"][model] in r["representation_id"],
            "Vector",
        )
        return {"vector": vector, "id": r["representation_id"]}
    require(
        r["objects"]
        and all(0.5 <= obj["score"] <= 1 and obj["label"] for obj in r["objects"]),
        "Detection",
    )
    return {"labels": sorted({obj["label"] for obj in r["objects"]})}


async def measure(client, token, cap, pin, audit, private):
    args = {"file_ref": token, "inputs": {}, "policy": POLICY}
    req = {"capabilities": [cap], **args}
    pre = await client.tool("preview", request=req)
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and pre["planning"]["steps"] == [cap],
        "Preview",
    )
    if audit:
        deny = await client.tool(
            "analyze",
            request={**req, "policy": {**POLICY, "exclude_models": [MODELS[cap]]}},
        )
        require(
            deny["status"] != "ok"
            and not deny.get("result")
            and not deny["execution"]["steps"]
            and not deny["execution"]["models_loaded"],
            "Model exclusion",
        )
    start = time.monotonic()
    out = await client.tool("analyze", request=req)
    seconds = time.monotonic() - start
    observed = extract(out, cap, pin)
    parity = []
    if audit:
        others = [
            await client.tool("ask", instruction=q, presentation="diagnostic", **args)
            for q in PROMPTS[cap]
        ]
        others.append(await asyncio.to_thread(cli, req))
        require(
            all(marker not in json.dumps(others) for marker in private),
            "CLI disclosure",
        )
        parity = [observed == extract(other, cap, pin) for other in others]
    return {
        "observed": observed,
        "seconds": seconds,
        "peak": out["execution"].get("peak_tree_rss_kib") or 0,
        "parity": parity,
        "denied": audit,
    }


async def run(home, probe):
    start = time.monotonic()
    pin = plan()
    if not probe:
        require(pin == json.loads(PLAN.read_text()), "Plan drift")
        WORK.mkdir()
    store = home / "models"
    (home / MARK).touch()
    private = [MARK, str(home), str(HERE.parent)]
    records = {}
    with ZipFile(coco.checked(coco.IMAGES)) as archive:
        async with connect({}, private) as client:
            overhead = time.monotonic() - start
            path = home / "sample.jpg"
            for index, (name, sha) in enumerate(population()):
                t = time.monotonic()
                raw = archive.read("val2017/" + name)
                require(hashlib.sha256(raw).hexdigest() == sha, "JPEG drift")
                path.write_bytes(raw)
                token = grant(path, ttl=pin["case_seconds"])["file_ref"]
                try:
                    row = {}
                    for key in list(MODELS)[:: 1 if index % 2 == 0 else -1]:
                        row[key] = await measure(
                            client, token, key, pin, index % 64 == 0, private
                        )
                finally:
                    revoke(token)
                row["elapsed"] = time.monotonic() - t
                if probe:
                    print(
                        {
                            k: (row[k]["parity"], row[k]["observed"].get("error"))
                            for k in MODELS
                        }
                    )
                    return
                with (WORK / f"{index}.json").open("x") as f:
                    json.dump(row, f, allow_nan=False)
                records[str(index)] = digest(WORK / f"{index}.json")
                if index % 16 == 0:
                    print(index + 1, SIZE, file=sys.stderr, flush=True)
    require(pin == plan() and store.is_dir(), "Final drift")
    with (WORK / "seal").open("x") as f:
        json.dump(
            {"plan": digest(PLAN), "hashes": records, "overhead": overhead},
            f,
            sort_keys=True,
        )


if __name__ == "__main__":
    action = sys.argv[1]
    require(action in ("plan", "run", "probe"), "Action")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "models").mkdir()
        for name in MODELS.values():
            (folder / "models" / name).symlink_to(
                (HERE.parent / "artifacts/store/models" / name).resolve(strict=True)
            )
        with patch.dict(os.environ, MODEL_POOL_HOME=tmp, XDG_RUNTIME_DIR=tmp):
            if action == "plan":
                print(json.dumps(plan(), indent=2))
            else:
                asyncio.run(run(folder, action == "probe"))
