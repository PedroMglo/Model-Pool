"""Q03 MGAB stratum. Seal predictions before reading any label columns."""

import asyncio
import csv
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
from check import HERE, LOCK, call, digest, require, server
from tsb_inventory import DATA, INDEX, extract, inventory

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint

POLICY = {"max_seconds": 60, "max_steps": 1, "max_mib": 1024, "max_threads": 1}
JOBS = 3
ENGINE = "97aebea802bf084c1ced330002e027d1d82ca24ce5c1fdb4a61d0b8a5f320967"
CASE_SECONDS = 1200
METRIC = {"window": 100, "version": "opt", "thresholds": 250, "mad_threshold": 3.0}


def payload(name, spec):
    with ZipFile(DATA / "U-index.part") as archive:
        info = archive.getinfo("TSB-AD-U/" + name)
    raw = extract(info, (DATA / spec["local"]).read_bytes())
    require(hashlib.sha256(raw).hexdigest() == spec["sha256"], "Source mismatch")
    rows = csv.reader(raw.decode().splitlines())
    require(next(rows) == ["Data", "Label"], "Unexpected schema")
    return rows


def robust(matrix):
    delta = np.abs(matrix - np.median(matrix, axis=0))
    scale = 1.4826 * np.median(delta, axis=0)
    # A nonconstant channel with zero MAD is still distinguishable from its median.
    return (delta / np.where(scale > 0, scale, np.finfo(float).eps)).max(axis=1)


async def predict(session, folder, name, spec):
    start = time.monotonic()
    matrix = np.asarray([[float(r[0])] for r in payload(name, spec)])
    require(
        matrix.shape == (spec["rows"], 1) and np.isfinite(matrix).all(),
        "Input mismatch",
    )
    output = {"scores": [], "baseline": [], "alerts": [], "ms": [], "rss_kib": []}
    for i in range(0, len(matrix), 1024):
        window = matrix[i : i + 1024]
        req = {
            "request": {
                "schema_version": 1,
                "capabilities": ["detect_anomalies"],
                "language": "en",
                "inputs": {"matrix": window.tolist()},
                "policy": POLICY,
            }
        }
        plan = await call(session, "preview", req)
        require(
            plan["status"] == "preview" and plan["execution"]["steps"] == [], "Preview"
        )
        before = time.monotonic()
        result = await call(session, "analyze", req)
        elapsed = 1000 * (time.monotonic() - before)
        execution = result["execution"]
        require(
            result["status"] == "ok"
            and execution["generative_calls"] == 0
            and execution["steps"] == ["detect_anomalies"],
            "Execution",
        )
        op = result["operations"][0]
        scores = op["result"]["scores"]
        require(
            op["evidence_id"]
            and op["provenance"]["engine"] == "sklearn-isolationforest"
            and len(scores) == len(window)
            and np.isfinite(scores).all(),
            "Provenance",
        )
        output["scores"].extend(-s for s in scores)
        output["alerts"].extend(i + j for j in op["result"]["anomalies"])
        output["baseline"].extend(robust(window).tolist())
        output["ms"].append(elapsed)
        output["rss_kib"].append(execution["peak_tree_rss_kib"])
        require(time.monotonic() - start <= CASE_SECONDS, "Case budget")
    output["total_seconds"] = time.monotonic() - start
    path = folder / (name + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(output, allow_nan=False))
    tmp.replace(path)
    print(name, len(output["ms"]), flush=True)
    return digest(path)


async def batch(folder, items):
    async with server() as (session, _):
        info = await call(session, "capabilities", {})
        require("detect_anomalies" in info["contracts"], "Missing capability")
        return {
            name: await predict(session, folder, name, spec) for name, spec in items
        }


def worker(args):
    models = (root() / "models").resolve()
    with tempfile.TemporaryDirectory() as home:
        (Path(home) / "models").symlink_to(models, target_is_directory=True)
        with patch.dict(os.environ, MODEL_POOL_HOME=home):
            require(fingerprint() == ENGINE, "Worker mismatch")
            return asyncio.run(batch(*args))


def run():
    spec = inventory()
    require(
        spec == json.loads(INDEX.read_text()) and fingerprint() == ENGINE,
        "Unexpected environment",
    )
    pin = {
        "engine": ENGINE,
        "lock": LOCK,
        "workers": JOBS,
        "index": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "loader": digest(HERE / "tsb_inventory.py"),
        "transport": digest(HERE / "check.py"),
        "policy": POLICY,
        "case_seconds": CASE_SECONDS,
        "metric": METRIC,
    }
    folder = DATA / hashlib.sha256(json.dumps(pin, sort_keys=True).encode()).hexdigest()
    folder.mkdir(exist_ok=True)
    with (folder / "receipt.json").open("x") as stream:
        json.dump(pin, stream, indent=2)
    print(folder, flush=True)
    sources = spec["acquired"]["MGAB"]["files"]
    todo = sorted(sources.items(), key=lambda item: (item[1]["split"], item[0]))
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        batches = pool.map(worker, [(folder, todo[i::JOBS]) for i in range(JOBS)])
        seals = {k: v for b in batches for k, v in b.items()}
    require(set(seals) == set(sources), "Missing series")
    (folder / "sealed.json").write_text(json.dumps(seals, sort_keys=True))


if __name__ == "__main__":
    run()
