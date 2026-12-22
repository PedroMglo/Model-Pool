"""Freeze a bilingual sample and run real speech recognition before seeing labels."""

import asyncio
import base64
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install, seal
from coraa import POLICY, extract, isolated
from disconnected_trial import network
from horizon_trial import save
from transcript_trial import DELIVERY, WHEEL

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

DATA = HERE.parent / "artifacts/benchmarks/v1"
WORK = DATA / "minds-audio"
INPUT = DATA / "minds/in"
READER = DATA / "Q05/reader/bin/python"
SOURCE = HERE / "minds-vectors-plan.json"
PLAN = HERE / "minds-audio-plan.json"
STAMP = WORK / "audio-seal.json"
MODEL = "whisper-base"
SIZES = {"pt-PT": 604, "en-US": 563}


def read(path):
    return json.loads(path.read_bytes())


def column(locale, name):
    require(locale in SIZES and name in ("intent_class", "transcription"), "Input")
    version, rows = json.loads(
        subprocess.check_output(
            [READER, "-I", "-B", HERE / "minds_read.py", locale, name], timeout=60
        )
    )
    require(version == "26.0.1" and len(rows) == SIZES[locale], "Column")
    return rows


def sample(locale):
    labels = column(locale, "intent_class")
    require(set(labels) == set(range(14)), "Intents")
    groups = []
    for label in range(14):
        ids = [i for i, intent in enumerate(labels) if intent == label]
        groups.append(
            sorted(ids, key=lambda i: seal(["audio-transfer", locale, i]))[:8]
        )
    require(all(len(row) == 8 for row in groups), "Insufficient items")
    return groups


def audio(locale, groups):
    ids = [i for row in groups for i in row]
    lines = subprocess.check_output(
        [READER, "-I", "-B", HERE / "minds_wave.py", locale],
        input=json.dumps(ids).encode(),
        timeout=60,
    ).splitlines()
    data = {
        i: base64.b64decode(raw, validate=True)
        for i, raw in zip(ids, lines, strict=True)
    }
    require(len(set(data.values())) == 112, "Duplicate recordings")
    return data


def pin():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "minds-audio", "Consumer")
    net = network()
    source = read(SOURCE)
    require(all(digest(INPUT / k) == v for k, v in source["files"].items()), "Source")
    delivery = read(DELIVERY)
    require(
        check_install(WHEEL, delivery["archive"]) == len(delivery["package"]), "Package"
    )
    with isolated(MODEL):
        receipt = verify_artifacts(MODEL)
        require(receipt["status"] == "ok", "Speech model")
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "delivery": digest(DELIVERY),
        "wheel": digest(WHEEL),
        "engine": engine,
        "model": MODEL,
        "revision": receipt["revision"],
        "policy": POLICY,
        "network": net,
        "source": "PolyAI MInDS-14, Gerz et al. CC BY 4.0. Archived train splits used for other text tasks. New audio experiment. No speaker independence assumed.",
        "input": digest(SOURCE),
        "files": source["files"],
        "population": SIZES,
        "selection": {locale: seal(sample(locale)) for locale in SIZES},
        "programs": {
            k: digest(HERE / k)
            for k in (
                "minds_audio.py",
                "minds_wave.py",
                "minds_read.py",
                "coraa.py",
                "check.py",
                "context_migration.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "falar_score.py",
                "transcript_trial.py",
                "../examples/transcript_review.py",
            )
        },
        "design": "8 clips per intent in each language, rank by SHA256 of audio-transfer, locale and row. No rerolls or replacements. Interleave languages. Adaptive decoding. Only anonymous authorized WAV and language to the MCP. Seal all predictions before reading the transcription column. Report token edit rate under FalAR scoring, counting empty results as omissions. No tuning.",
        "transfer": "Compare excerpt identity using 2 folds of 4 per intent per language. Left always one fold. Right same fold (full), first two per intent plus last two opposite (partial), or all opposite (none). Shuffle both lists separately. Missing ASR counts as withheld across methods. Evaluate original 12 alternatives and conservative lexical check requiring strong plus a shared four-token span and edit distance at most 40% of longer token count. Utility TP minus 49 FP. Require 98% precision, 80% recall and strictly beat all controls on positives in both languages and zero false links when disjoint. Diagnostic only.",
    }


async def recognize(client, home, lang, raw, plan):
    import av

    path = home / "clip.wav"
    path.write_bytes(raw)
    with (
        path.open("rb") as stream,
        av.open(stream, format="wav", options={"protocol_whitelist": "pipe"}) as wav,
    ):
        duration = sum(f.samples / f.sample_rate for f in wav.decode(audio=0))
    require(0 < duration <= 300, "Duration")
    token = grant(path, ttl=300)["file_ref"]
    try:
        req = {
            "file_ref": token,
            "policy": POLICY,
            "language": lang,
            "capabilities": ["transcribe"],
            "inputs": {"speech_decoding": "adaptive"},
        }
        preview = await call(client, "preview", {"request": req})
        require(
            preview["status"] == "preview"
            and preview["planning"]["graph"][-1]["speech_decoding"] == "adaptive"
            and not preview["execution"]["steps"]
            and preview["execution"]["models_loaded"]
            == preview["execution"]["generative_calls"]
            == 0,
            "Preview",
        )
        start = time.monotonic()
        result = await call(client, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        for response in (preview, result):
            serialized = json.dumps(response)
            require(
                all(s not in serialized for s in (token, str(home), str(HERE.parent))),
                "Disclosure",
            )
        row = extract(result, MODEL, plan["revision"], "adaptive", duration)
        ex = result["execution"]
        require(
            0 < elapsed <= POLICY["max_seconds"]
            and (ex.get("peak_tree_rss_kib") or 0) <= 1024 * POLICY["max_mib"],
            "Budget",
        )
        return dict(
            row,
            seconds=elapsed,
            peak=ex.get("peak_tree_rss_kib"),
            duration=duration,
            loads=ex["models_loaded"],
            steps=ex["steps_used"],
            status=result["status"],
            evidence=seal(result.get("evidence", [])),
        )
    finally:
        require(revoke(token)["status"] == "revoked", "Revocation")


def recordings():
    clips = {}
    for locale in SIZES:
        groups = sample(locale)
        for idx, raw in audio(locale, groups).items():
            clips[locale, idx] = raw
    return clips


def location(locale, idx):
    return WORK / "clips" / (seal([locale, idx]) + ".json")


async def run():
    plan = read(PLAN)
    require(not STAMP.exists() and pin() == plan, "Audio plan")
    clips = recordings()
    ordered = [
        sorted((key for key in clips if key[0] == locale), key=seal) for locale in SIZES
    ]
    hashes = {}
    with isolated(MODEL) as home:
        async with server() as (client, protocol):
            for pair in zip(*ordered, strict=True):
                for locale, idx in pair:
                    path = location(locale, idx)
                    raw = clips[locale, idx]
                    identity = {
                        "plan": digest(PLAN),
                        "audio": hashlib.sha256(raw).hexdigest(),
                        "key": path.stem,
                    }
                    if not path.exists():
                        value = await recognize(client, home, locale[:2], raw, plan)
                        save(path, dict(value, identity=identity))
                    require(read(path)["identity"] == identity, "Stale data")
                    hashes[path.name] = digest(path)
                print(len(hashes), flush=True)
    require(len(hashes) == 224 and pin() == plan, "Inventory drift")
    save(STAMP, {"predictions": hashes, "plan": digest(PLAN), "protocol": protocol})


if __name__ == "__main__":
    with (WORK / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(PLAN, pin())
        elif sys.argv[1:] == ["run"]:
            asyncio.run(asyncio.wait_for(run(), 3600))
        else:
            raise SystemExit(2)
