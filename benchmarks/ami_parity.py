"""Descriptive speech repeatability on previously transcribed AMI recordings."""

import asyncio
import json
import sys
import time
import wave
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import ami_asr as asr
from check import HERE, call, digest, require, server

from model_pool_mcp.references import grant, revoke

WORK = asr.WORK.parent / "decoding"
SOURCE = HERE / "results/m05-asr.json"


def freeze():
    pin = asr.pin()
    original = json.loads(SOURCE.read_text())
    require(
        original["sealed"] == digest(asr.WORK / "sealed.json")
        and original["receipt"]["model"] == pin["model"],
        "Original",
    )
    return {
        "engine": pin["engine"],
        "model": pin["model"],
        "source": digest(SOURCE),
        "adapter": digest(Path(__file__)),
        "helper": digest(HERE / "ami_asr.py"),
        "policy": asr.POLICY,
        "prompts": asr.PROMPTS,
        "scope": "Repeatability only. Compare exact ordered segments and whitespace-normalized text from the same first 300 seconds on four interfaces, using provider defaults and fixed temperature. Every twentieth recording and its successor. All audio previously processed. No accuracy or promotion claim.",
    }


async def measure(client, path, mode, seconds, pin):
    token = grant(path, ttl=1200)["file_ref"]
    before = time.monotonic()
    try:
        args = {
            "file_ref": token,
            "inputs": {"speech_decoding": mode},
            "policy": asr.POLICY,
        }
        req = {**args, "capabilities": ["transcribe"], "language": "en"}
        plan = await call(client, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["graph"][-1]["speech_decoding"] == mode,
            "Preview",
        )
        results = {"analyze": await call(client, "analyze", {"request": req})}
        for lang, prompt in asr.PROMPTS.items():
            results[lang] = await call(
                client, "ask", dict(args, instruction=prompt, presentation="diagnostic")
            )
        results["cli"] = await asyncio.to_thread(asr.cli, req)
        segments = {}
        statuses = {}
        peak = 0
        for key, out in results.items():
            row = asr.extract(out, seconds, pin["model"])
            if row["status"] == "ok":
                require(
                    out["operations"][0]["provenance"]["speech_decoding"] == mode,
                    "Mode",
                )
            segments[key] = row["segments"]
            statuses[key] = row.get("error", row["status"])
            peak = max(peak, row["peak_kib"] or 0)
        texts = {
            k: " ".join(" ".join(t for _, _, t in v).split())
            for k, v in segments.items()
        }
        return {
            "status": statuses,
            "seconds": time.monotonic() - before,
            "peak": peak,
            "segments": {k: len(v) for k, v in segments.items()},
            "words": {k: len(v.split()) for k, v in texts.items()},
            "exact": {
                k: bool(v) and v == segments["analyze"]
                for k, v in segments.items()
                if k != "analyze"
            },
            "text": {
                k: bool(v) and v == texts["analyze"]
                for k, v in texts.items()
                if k != "analyze"
            },
        }
    finally:
        revoke(token)


async def shard(items, pin):
    with asr.isolated() as folder:
        async with server() as (client, _):
            caps = await call(client, "capabilities", {})
            require(
                "fixed" in caps["contracts"]["transcribe"]["speech_decoding"],
                "Discovery",
            )
            for n, (name, meta) in items:
                path = asr.recording(name)
                require(digest(path) == meta["sha256"], "Audio")
                frames = min(asr.FRAMES, meta["frames"])
                with wave.open(str(path), "rb") as wav:
                    raw = asr.downmix(wav.readframes(frames), frames, meta["channels"])
                clip = folder / "sample.wav"
                with wave.open(str(clip), "wb") as wav:
                    wav.setparams((1, 2, asr.RATE, 0, "NONE", "not compressed"))
                    wav.writeframes(raw)
                modes = ["adaptive", "fixed"]
                if n // 20 % 2:
                    modes.reverse()
                for mode in modes:
                    data = await measure(client, clip, mode, frames / asr.RATE, pin)
                    with (WORK / f"{n}-{mode}.json").open("x") as f:
                        json.dump(data, f)
                    print(n, mode, file=sys.stderr, flush=True)


def worker(args):
    asyncio.run(shard(*args))


def run():
    pin = freeze()
    files = json.loads(asr.INDEX.read_text())["files"]
    groups = [list(enumerate(sorted(files.items())))[i::20] for i in range(2)]
    require(list(map(len, groups)) == [7, 7], "Scope")
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, [(items, pin) for items in groups]))
    require(pin == freeze(), "Drift")
    report = {}
    for items, label in zip(groups, ("original", "additional"), strict=True):
        report[label] = {}
        for mode in ("adaptive", "fixed"):
            rows = [
                json.loads((WORK / f"{i}-{mode}.json").read_text()) for i, _ in items
            ]
            report[label][mode] = {
                "n": len(rows),
                "statuses": dict(
                    Counter(s for r in rows for s in r["status"].values())
                ),
                "seconds": sum(r["seconds"] for r in rows),
                "peak_kib": max(r["peak"] for r in rows),
                "all_exact": sum(all(r["exact"].values()) for r in rows),
                "all_text": sum(all(r["text"].values()) for r in rows),
                "words": sum(r["words"]["analyze"] for r in rows),
                "parity": {
                    kind: {
                        k: sum(r[kind][k] for r in rows) for k in ("pt", "en", "cli")
                    }
                    for kind in ("exact", "text")
                },
            }
    return {"receipt": pin, "groups": report}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
