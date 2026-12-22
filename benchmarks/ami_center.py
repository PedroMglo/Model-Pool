"""Descriptive AMI speech comparison. Freeze predictions before reading any words."""

import asyncio
import json
import os
import sys
import time
import wave
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import ami_asr as asr
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from media_inventory import AMI_HASH

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

ROOT = HERE.parent / "artifacts/benchmarks/v1"
WORK = ROOT / "amicenter"
SECONDS = 120
SIZE = SECONDS * asr.RATE
MODES = ("adaptive", "fixed")
EVENTS = WORK / "events"
PLAN = WORK / "plan.json"
SEALED = WORK / "sealed.json"
REPORT = HERE / "results/ami-center.json"


def layout():
    data = json.loads(asr.INDEX.read_bytes())
    require(
        data["protocol"] == LOCK
        and data["adapter"] == digest(HERE / "ami_mirror.py")
        and data["inventory"] == digest(HERE / "media-files.json"),
        "Audio inventory",
    )
    items = {}
    for key, meta in sorted(data["files"].items()):
        if meta["split"] == "test":
            first = (meta["frames"] - SIZE) // 2
            require(first >= asr.FRAMES, "Overlaps first window")
            items[key] = {**meta, "first": first}
    require(
        len(items) == 20
        and Counter(k[:-1] for k in items).most_common()
        == [(k, 4) for k in sorted({k[:-1] for k in items})],
        "Incomplete groups",
    )
    return items


def pin():
    verify()
    archive = json.loads((HERE / "results/delivery-sessiontime.json").read_bytes())[
        "archive"
    ]
    check_install(
        ROOT / "rebuilt-sessiontime/model_pool_mcp-0.5.1-py3-none-any.whl", archive
    )
    with asr.isolated():
        model = verify_artifacts("whisper-base")
        require(
            model["status"] == "ok"
            and model["revision"] == "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
            "Whisper revision",
        )
        return {
            "protocol": LOCK,
            "network": network(),
            "archive": archive,
            "engine": fingerprint(),
            "revision": model["revision"],
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "ami_center.py",
                    "ami_asr.py",
                    "ami_mirror.py",
                    "ami_clock.py",
                    "falar_score.py",
                    "media_inventory.py",
                    "check.py",
                    "isolation_probe.py",
                    "context_migration.py",
                    "disconnected_trial.py",
                    "horizon_trial.py",
                    "observation/sitecustomize.py",
                )
            },
            "index": digest(asr.INDEX),
            "annotations": AMI_HASH,
            "items": layout(),
            "seconds": SECONDS,
            "workers": asr.JOBS,
            "prompts": asr.PROMPTS,
            "policy": asr.POLICY,
            "design": "Previously processed test audio. Center 120 s, same PCM for both modes. Alternate order by sorted index. Primary MCP analyze. Ask PT/EN and CLI parity only on first meeting per group. No retries or promotion.",
            "score": "ASCII alphanumeric casefold tokens per ami_clock. Human words with midpoint in half-open clip, sorted by midpoint then channel then position. Sensitivity sort by onset on same tokens. Sum Levenshtein edits per meeting per reference word, diagonal then deletion on ties. Failures count as silence. Fixed minus adaptive. Paired percentile 95% resampling five participant groups exhaustively. Not an official AMI metric.",
        }


async def measure(client, clip, mode, extra, revision):
    token = grant(clip, ttl=1200)["file_ref"]
    try:
        args = {
            "file_ref": token,
            "inputs": {"speech_decoding": mode},
            "policy": asr.POLICY,
        }
        req = {**args, "capabilities": ["transcribe"], "language": "en"}
        plan = await client.tool("preview", request=req)
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["graph"][-1]["speech_decoding"] == mode,
            "Preview",
        )
        rows = {}
        for name in ["analyze", *asr.PROMPTS, "cli"] if extra else ["analyze"]:
            before = time.monotonic()
            if name == "cli":
                out = await asyncio.to_thread(asr.cli, req)
            elif name == "analyze":
                out = await client.tool(name, request=req)
            else:
                out = await client.tool(
                    "ask",
                    **args,
                    instruction=asr.PROMPTS[name],
                    presentation="diagnostic",
                )
            elapsed = time.monotonic() - before
            require(
                token not in json.dumps(out)
                and str(HERE.parent) not in json.dumps(out),
                "Private material",
            )
            row = asr.extract(out, SECONDS, revision)
            if row["status"] == "ok":
                require(
                    out["operations"][0]["provenance"]["speech_decoding"] == mode,
                    "Mode",
                )
            rows[name] = {**row, "seconds": elapsed}
        return rows
    finally:
        revoke(token)


async def shard(items, revision):
    with asr.isolated() as folder:
        async with connect({}, [str(HERE.parent)]) as client:
            for n, (key, meta) in items:
                path = asr.recording(key)
                require(digest(path) == meta["sha256"], "Audio changed")
                with wave.open(str(path), "rb") as wav:
                    require(
                        (
                            wav.getframerate(),
                            wav.getsampwidth(),
                            wav.getnframes(),
                            wav.getnchannels(),
                        )
                        == (asr.RATE, 2, meta["frames"], meta["channels"]),
                        "Format",
                    )
                    wav.setpos(meta["first"])
                    raw = asr.downmix(wav.readframes(SIZE), SIZE, meta["channels"])
                clip = folder / "sample.wav"
                with wave.open(str(clip), "wb") as wav:
                    wav.setparams((1, 2, asr.RATE, 0, "NONE", "not compressed"))
                    wav.writeframes(raw)
                for mode in MODES[:: (-1 if n % 2 else 1)]:
                    result = await measure(client, clip, mode, n % 4 == 0, revision)
                    save(WORK / f"{key}-{mode}.json", result)
                    print(n, mode, flush=True)


def worker(items, revision):
    asyncio.run(shard(items, revision))


def receipts(plan):
    events = Counter(EVENTS.read_text().splitlines())
    require(
        events == {"server": 3, "worker": 70, "cli": 10, "started": 83},
        "Unexpected process or network event",
    )
    return {
        "plan": digest(PLAN),
        "events": dict(events),
        "events_digest": digest(EVENTS),
        "outputs": {
            f: digest(WORK / f)
            for k in plan["items"]
            for m in MODES
            for f in [f"{k}-{m}.json"]
        },
    }


def run():
    plan = pin()
    require(not EVENTS.exists() and not SEALED.exists(), "Existing attempt")
    save(PLAN, plan)
    items = list(enumerate(plan["items"].items()))
    before = time.monotonic()
    with (
        patch.dict(
            os.environ,
            MODEL_POOL_TEST_EVENTS=str(EVENTS),
            PYTHONPATH=str(HERE / "observation")
            + os.pathsep
            + os.environ["PYTHONPATH"],
        ),
        ProcessPoolExecutor(max_workers=asr.JOBS) as pool,
    ):
        jobs = [
            pool.submit(worker, items[i :: asr.JOBS], plan["revision"])
            for i in range(asr.JOBS)
        ]
        for job in jobs:
            job.result()
    elapsed = time.monotonic() - before
    require(plan == pin(), "Drift")
    save(SEALED, {**receipts(plan), "elapsed": elapsed})


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        run()
    elif sys.argv[1:] == ["verify"]:
        require(json.loads(PLAN.read_bytes()) == pin(), "Plan drift")
        seal = json.loads(SEALED.read_bytes())
        require(
            seal
            == {**receipts(json.loads(PLAN.read_bytes())), "elapsed": seal["elapsed"]},
            "Changed predictions",
        )
    else:
        raise SystemExit("run | verify")
