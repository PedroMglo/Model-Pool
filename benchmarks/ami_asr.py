"""M05 audio arm. Fixed non-overlapping PCM clips. No transcripts or labels."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import wave
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from ami_mirror import AUDIO, INDEX, recording
from check import HERE, LOCK, call, digest, require, server, verify

WORK = AUDIO.parent / "recognition"
POLICY = {"max_seconds": 240, "max_mib": 2600, "max_threads": 3, "max_steps": 1}
PROMPTS = {"pt": "Transcreve o áudio em inglês.", "en": "Transcribe the English audio."}
RATE = 16000
FRAMES = 300 * RATE
JOBS = 3
LIMIT = 4800


@contextmanager
def isolated():
    from model_pool_mcp.catalog import root

    weights = (root() / "models/whisper-base").resolve(strict=True)
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
    ):
        models = Path(home) / "models"
        models.mkdir()
        (models / "whisper-base").symlink_to(weights)
        yield Path(home)


def pin():
    from ami_clock import CLOCK
    from media_inventory import inventory

    from model_pool_mcp.policy import fingerprint
    from model_pool_mcp.provision import verify_artifacts

    verify()
    files = json.loads(INDEX.read_text())
    aligned = json.loads((HERE / "results/m05-clock.json").read_text())
    manifest = HERE / "media-files.json"
    require(
        files["protocol"] == LOCK
        and files["adapter"] == digest(HERE / "ami_mirror.py")
        and files["inventory"] == aligned["inventory"] == digest(manifest)
        and aligned["clock"] == digest(CLOCK)
        and inventory() == json.loads(manifest.read_text())
        and len(files["files"]) == 137,
        "Source",
    )
    with isolated():
        model = verify_artifacts("whisper-base")
        require(model["status"] == "ok", "Speech model")
        return {
            "protocol": LOCK,
            "adapter": digest(Path(__file__)),
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "check.py",
                    "ami_download.py",
                    "ami_mirror.py",
                    "ami_clock.py",
                    "ami_retrieval.py",
                    "results/m05-clock.json",
                    "mmlong_rank.py",
                    "mmlong_inventory.py",
                    "scifact_score.py",
                    "scifact.py",
                    "qmsum_rank.py",
                    "qmsum_score.py",
                    "media_inventory.py",
                    "paired.py",
                )
            },
            "engine": fingerprint(),
            "model": model["revision"],
            "inputs": digest(INDEX),
            "policy": POLICY,
            "prompts": PROMPTS,
            "workers": JOBS,
            "mix": "Preserve mono. For stereo, floor the arithmetic mean of both signed PCM samples using int32. Unchanged clock.",
            "case_seconds": LIMIT,
            "scope": "One English mixed headset per meeting. Consecutive windows of at most 300 seconds. Discovery, preview and analyze. Ask PT, EN and CLI on first clip of every 20th meeting, sorted by ID. Independent of question text. Errors kept as unobserved intervals. No retry.",
            "joint": "Retrospective lexical comparison only. Assign supplied turns and ASR segments to 30-second bins by midpoint. BM25 first three nonempty bins per question. Map bins onto timed turn midpoints in evaluation. Unmapped relevant turns remain misses. Group by shared meeting participants, official splits. No use of turn boundaries at ASR time.",
        }


def windows(frames):
    require(frames > 0, "Empty recording")
    return [(i, min(i + FRAMES, frames)) for i in range(0, frames, FRAMES)]


def downmix(audio, frames, channels):
    require(channels in (1, 2) and len(audio) == frames * channels * 2, "Frames")
    if channels == 1:
        return audio
    import numpy as np

    pairs = np.frombuffer(audio, dtype="<i2").reshape(-1, 2)
    mixed = pairs.sum(axis=1, dtype=np.int32) // 2
    return mixed.astype("<i2").tobytes()


def cli(req):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        capture_output=True,
        check=False,
        text=True,
        timeout=265,
    )
    return json.loads(p.stdout)


def extract(out, duration, revision):
    ex = out["execution"]
    require(not ex["generative_calls"] and ex["steps_used"] <= 1, "Budget")
    row = {
        "status": out["status"],
        "peak_kib": ex.get("peak_tree_rss_kib"),
        "loads": ex["models_loaded"],
        "segments": [],
    }
    if out["status"] != "ok":
        require(not out.get("result"), "Partial speech")
        row["error"] = (out.get("error") or {}).get("code", out["status"])
        return row
    source = out["operations"][0]["provenance"]
    require(
        ex["steps"] == ["transcribe"]
        and ex["models_loaded"] == 1
        and source["model"] == "whisper-base"
        and source["revision"] == revision
        and out["evidence"]
        and out["result_evidence"],
        "Trace",
    )
    for segment in out["result"]["segments"]:
        a, b, text = segment["start"], segment["end"], segment["text"]
        require(0 <= a < b <= duration + 0.001 and text.strip(), "Segment")
        row["segments"].append([a, b, text])
    require(row["segments"], "Empty success")
    return row


async def transcribe(session, path, frames, audit, receipt):
    from model_pool_mcp.references import grant, revoke

    token = grant(path, ttl=1200)["file_ref"]
    req = {
        "capabilities": ["transcribe"],
        "file_ref": token,
        "language": "en",
        "policy": POLICY,
        "inputs": {},
    }

    def read(out):
        return extract(out, frames / RATE, receipt["model"])

    try:
        plan = await call(session, "preview", {"request": req})
        require(plan["status"] == "preview" and not plan["execution"]["steps"], "Plan")
        start = time.monotonic()
        result = read(await call(session, "analyze", {"request": req}))
        result["seconds"] = time.monotonic() - start
        if audit:
            others = {}
            for lang, prompt in PROMPTS.items():
                others[lang] = read(
                    await call(
                        session,
                        "ask",
                        {
                            "instruction": prompt,
                            "file_ref": token,
                            "policy": POLICY,
                            "inputs": {},
                            "presentation": "diagnostic",
                        },
                    )
                )
            others["cli"] = read(await asyncio.to_thread(cli, req))
            result["parity"] = {
                k: bool(result["segments"]) and v["segments"] == result["segments"]
                for k, v in others.items()
            }
        return result
    finally:
        revoke(token)


async def shard(items, receipt):
    from model_pool_mcp.policy import fingerprint

    with isolated() as home:
        require(fingerprint() == receipt["engine"], "Store")
        async with server() as (session, _):
            require(
                "transcribe" in (await call(session, "capabilities", {}))["contracts"],
                "Discovery",
            )
            for n, (key, item) in items:
                path = recording(key)
                require(digest(path) == item["sha256"], "Audio changed")
                with wave.open(str(path), "rb") as wav:
                    total = 0
                    for i, (start, end) in enumerate(windows(item["frames"])):
                        dest = WORK / f"{key}-{i:03}.json"
                        marker = dest.with_suffix(".started")
                        if dest.exists():
                            row = json.loads(dest.read_text())
                            require(
                                row["frames"] == [start, end]
                                and marker.read_text() == digest(dest),
                                "Saved clip",
                            )
                            total += row["elapsed"]
                            continue
                        require(not marker.exists(), "Interrupted clip requires review")
                        marker.touch(exist_ok=False)
                        tick = time.monotonic()
                        wav.setpos(start)
                        audio = downmix(
                            wav.readframes(end - start), end - start, item["channels"]
                        )
                        clip = home / "clip.wav"
                        with wave.open(str(clip), "wb") as stream:
                            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                            stream.writeframes(audio)
                        row = await transcribe(
                            session, clip, end - start, n % 20 == 0 and i == 0, receipt
                        )
                        row["elapsed"] = time.monotonic() - tick
                        row["frames"] = [start, end]
                        total += row["elapsed"]
                        require(total < LIMIT, "Meeting time")
                        with dest.open("x") as f:
                            json.dump(row, f, allow_nan=False)
                        marker.write_text(digest(dest))


def execute(args):
    asyncio.run(shard(*args))


def run():
    receipt = pin()
    files = json.loads(INDEX.read_text())["files"]
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    todo = list(enumerate(sorted(files.items())))
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(execute, [(todo[i::JOBS], receipt) for i in range(JOBS)]))
    require(receipt == pin(), "Drift")
    hashes = {}
    for key, item in files.items():
        for i in range(math.ceil(item["frames"] / FRAMES)):
            path = WORK / f"{key}-{i:03}.json"
            hashes[path.name] = digest(path)
            require(
                path.with_suffix(".started").read_text() == hashes[path.name], "Seal"
            )
    with (WORK / "sealed.json").open("x") as f:
        json.dump(hashes, f, sort_keys=True)
    print(len(hashes))


if __name__ == "__main__":
    run()
