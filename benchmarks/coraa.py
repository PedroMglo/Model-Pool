"""Additional European Portuguese evaluation. Test only, no transcripts during inference."""

import asyncio
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, call, digest, require, server, verify
from falar_mcp import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts"
ROOT = BASE / "benchmarks/v1/M01"
ZIP = ROOT / "coraa/test.zip"
CSV = ROOT / "coraa-test.csv"
SHA = "4dd6cb9e658c83e45496058dbae8f08ade55eafe1ae617094000f6ef042f7238"
LIST = "8c9ac8576e4269244347895a8b832b971f50b3aad23a52fbfd3fe4176f7ebfcf"
WORK = ROOT / "pt-decoding"
POLICY = {"max_seconds": 90, "max_threads": 2, "max_steps": 1, "max_mib": 3072}
MODELS = {"whisper-base": BASE / "store", "whisper-small": BASE / "asr-pool"}
MODES = ["adaptive", "fixed"]
PROMPTS = [
    "Transcreve o áudio em português europeu.",
    "Transcribe the European Portuguese audio.",
]
LIMIT = 1200


def index(labels=False):
    require(digest(CSV) == LIST, "Metadata")
    rows = {}
    with CSV.open(encoding="utf-8", newline="") as stream:
        for i, row in enumerate(csv.DictReader(stream), 1):
            if row["variety"] != "pt_pt":
                continue
            path = row["file_path"]
            require(
                row["dataset"] == "TEDx Talks"
                and re.fullmatch(r"[\w/-]+-\d+\.wav", path),
                "Path",
            )
            key = seal(path)
            require(key not in rows, "Duplicate path")
            rows[key] = row["text"] if labels else (path, seal(path.rsplit("-", 1)[0]))
    require(i == 12676 and len(rows) == 326, "Partition")
    return rows


@contextmanager
def isolated(name):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(
            os.environ,
            MODEL_POOL_HOME=home,
            MODEL_POOL_PT_UPGRADE="1",
            XDG_RUNTIME_DIR=home,
        ),
    ):
        models = Path(home) / "models"
        models.mkdir()
        (models / name).symlink_to(
            (MODELS[name] / "models" / name).resolve(strict=True)
        )
        yield Path(home)


def pin():
    verify()
    files = index()
    with ZIP.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == SHA, "ZIP")
    with ZipFile(ZIP) as archive:
        require(
            len(archive.namelist()) == len(set(archive.namelist())),
            "Repeated archive entry",
        )
        for path, _ in files.values():
            info = archive.getinfo(path)
            require(0 < info.file_size <= 16 * 1024**2, "Member")
    models = {}
    for name in MODELS:
        with isolated(name):
            info = verify_artifacts(name)
            require(info["status"] == "ok", "Weights")
            models[name] = {"revision": info["revision"], "engine": fingerprint()}
    return {
        "lock": LOCK,
        "hardware": seal(
            [
                next(
                    line
                    for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "adapter": digest(Path(__file__)),
        "falar": digest(HERE / "falar-inputs.json"),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "falar_mcp.py",
                "falar_score.py",
                "paired.py",
                "coraa_score.py",
            )
        },
        "source": "https://huggingface.co/datasets/gabrielrstan/CORAA-v1.1/tree/719c91226a79f5f9a8984145f15f29626eabc29a",
        "license": "CC BY-NC-ND 4.0 per authors. Local noncommercial research, aggregates only.",
        "sha256": SHA,
        "metadata": LIST,
        "partition": seal(sorted(files)),
        "clips": len(files),
        "recordings": len({group for _, group in files.values()}),
        "policy": POLICY,
        "models": models,
        "decoding": MODES,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "scope": "All test pt_pt clips. One source. Recording approximated by path without segment suffix. Preview and analyze all, PT and EN ask and CLI every tenth sorted ID, alternate modes. Both providers use two threads, private stores. Total case bound includes shared preparation and sum of both provider durations. No tuning.",
        "metrics": "Pooled WER as in FalAR. Errors count as empty transcripts. Paired intervals by recording. Joint evaluator compares exact ordered nonempty sequences of negations and numeric tokens separately. Agreement requires two identical nonempty sequences. Denominator for positive coverage is clips with a reference occurrence. Score false positives also on negative clips. No independence or semantic verification claim.",
    }


def extract(out, model, revision, mode, duration):
    ex = out["execution"]
    require(ex["generative_calls"] == 0 and ex["steps_used"] <= 1, "Execution")
    if out["status"] != "ok":
        require(not out.get("result"), "Partial result")
        return {"error": (out.get("error") or {}).get("code", out["status"])}
    source = out["operations"][0]["provenance"]
    segments = [
        [s[k] for k in ("start", "end", "text")] for s in out["result"]["segments"]
    ]
    require(
        source["model"] == model
        and source["revision"] == revision
        and source["speech_decoding"] == mode
        and ex["models_loaded"] == 1
        and ex["steps"] == ["transcribe"]
        and out["evidence"]
        and out["result_evidence"]
        and segments
        and all(0 <= a < b <= duration + 0.001 and t.strip() for a, b, t in segments),
        "Speech",
    )
    return {"segments": segments}


async def measure(client, token, model, revision, mode, duration, audit):
    args = {"file_ref": token, "policy": POLICY, "inputs": {"speech_decoding": mode}}
    req = {**args, "capabilities": ["transcribe"], "language": "pt"}
    plan = await call(client, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"]["graph"][-1]["speech_decoding"] == mode,
        "Preview",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    row = extract(out, model, revision, mode, duration)
    checks = []
    if audit:
        others = [
            await call(
                client, "ask", dict(args, instruction=q, presentation="diagnostic")
            )
            for q in PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        for answer in others:
            actual = extract(answer, model, revision, mode, duration)
            checks.append("segments" in row and actual == row)
    return dict(
        row,
        seconds=elapsed,
        peak=out["execution"].get("peak_tree_rss_kib"),
        parity=checks,
    )


async def shard(model, pin):
    import av

    info = pin["models"][model]
    with isolated(model) as home, ZipFile(ZIP) as archive:
        require(fingerprint() == info["engine"], "Provider")
        async with server() as (client, _):
            caps = await call(client, "capabilities", {})
            require(
                "fixed" in caps["contracts"]["transcribe"]["speech_decoding"],
                "Discovery",
            )
            for i, (key, (path, _)) in enumerate(sorted(index().items())):
                start = time.monotonic()
                clip = home / "clip.wav"
                clip.write_bytes(archive.read(path))
                with (
                    clip.open("rb") as stream,
                    av.open(
                        stream, format="wav", options={"protocol_whitelist": "pipe"}
                    ) as wav,
                ):
                    duration = sum(
                        frame.samples / frame.sample_rate
                        for frame in wav.decode(audio=0)
                    )
                require(0 < duration <= 300, "Duration")
                token = grant(clip, ttl=LIMIT)["file_ref"]
                try:
                    rows = {}
                    for mode in MODES if i % 2 == 0 else MODES[::-1]:
                        rows[mode] = await measure(
                            client,
                            token,
                            model,
                            info["revision"],
                            mode,
                            duration,
                            i % 10 == 0,
                        )
                finally:
                    revoke(token)
                record = {
                    "rows": rows,
                    "sha256": digest(clip),
                    "duration": duration,
                    "elapsed": time.monotonic() - start,
                }
                require(record["elapsed"] < LIMIT, "Provider deadline")
                with (WORK / f"{model}-{key}.json").open("x") as f:
                    json.dump(record, f, allow_nan=False)
                if i % 25 == 0:
                    print(model, i + 1, file=sys.stderr, flush=True)
        require(fingerprint() == info["engine"], "Drift")


def worker(args):
    asyncio.run(shard(*args))


def predict():
    start = time.monotonic()
    receipt = pin()
    require(
        receipt == json.loads((HERE / "coraa-plan.json").read_text()), "Plan changed"
    )
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    setup = time.monotonic() - start
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, [(model, receipt) for model in MODELS]))
    require(pin() == receipt, "Drift")
    hashes = {}
    for key in index():
        cost = setup
        for model in MODELS:
            path = WORK / f"{model}-{key}.json"
            cost += json.loads(path.read_text())["elapsed"]
            hashes[path.name] = digest(path)
        require(cost < LIMIT, "Total budget")
    with (WORK / "sealed.json").open("x") as f:
        json.dump({"setup": setup, "hashes": hashes}, f, sort_keys=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["predict"]:
        predict()
    elif sys.argv[1:] == ["inventory"]:
        print(len(index()), len({group for _, group in index().values()}))
    elif sys.argv[1:] == ["plan"]:
        print(json.dumps(pin(), indent=2, sort_keys=True))
    else:
        raise SystemExit("inventory, plan or predict")
