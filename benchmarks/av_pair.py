"""Revisit already authorized media in two instruction languages with no transcripts."""

import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path

import falar_audio as fala
import ocw
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from page_pair import query

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "avask"
PLAN = HERE / "av-pair-plan.json"
WHEEL = BASE / "rebuilt-headerfix/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "b2249b5228657aca08b1e90a28facdef7aba1475f946df974957804ccc3669f0"
INDICES = [0, 7, 14, 21]
PROMPTS = {
    "video": {
        "pt": ["Análise de vídeo com fala em inglês."],
        "en": ["Video analysis with English speech."],
    },
    "speech": {
        "pt": ["Transcreve o áudio em inglês."],
        "en": ["Transcribe the English audio."],
    },
    "auto": {
        "pt": [
            "Transcreve este áudio.",
            "Transcreva a gravação.",
            "Transcrição da fala.",
            "Transcrever o áudio.",
        ],
        "en": [
            "Transcribe this audio.",
            "Transcribe the recording.",
            "Speech to text.",
            "Transcribe the audio.",
        ],
    },
    "hint": {
        "pt": [
            "Transcreve este áudio em português.",
            "Transcreva a gravação em português.",
            "Transcrição da fala em português.",
            "Transcrever o áudio em português.",
        ],
        "en": [
            "Transcribe this Portuguese audio.",
            "Transcribe the Portuguese recording.",
            "Portuguese speech to text.",
            "Transcribe the Portuguese audio.",
        ],
    },
}
POLICY = {
    "max_seconds": 60,
    "max_threads": 2,
    "max_steps": 4,
    "max_mib": 4096,
    "exclude": ["detect_objects"],
}
CASE = 90


def environment(wheel, sha, names):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "media-review", "Consumer")
    models = {}
    for name in names:
        record = verify_artifacts(name)
        require(record["status"] == "ok", "Model")
        models[name] = record["revision"]
    return {
        "protocol": LOCK,
        "wheel": sha,
        "installed": check_install(wheel, sha),
        "engine": fingerprint(),
        "models": models,
        "network": network(),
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
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "av_pair.py",
                "page_pair.py",
                "context_migration.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "math_titles.py",
                "horizon_trial.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
            )
        },
    }


def sample():
    meta = json.loads(ocw.MANIFEST.read_text())
    require(
        len(meta["clips"]) == 22
        and meta["original"] == ocw.VIDEO
        and meta["adapter"] == digest(HERE / "ocw_packets.py"),
        "Lecture inventory",
    )
    clips = [meta["clips"][i] for i in INDICES]
    for row in clips:
        require(
            digest(ocw.BASE / "clips" / row["file"]) == row["sha256"]
            and max(row[k]["drift"] for k in ("v", "a")) < 0.00001,
            "Clip",
        )
    raw = json.loads(fala.INPUTS.read_text())
    require(
        raw["adapter"] == digest(HERE / "falar_audio.py")
        and raw["inventory"] == digest(fala.INDEX),
        "FalAR inventory",
    )
    selected = []
    for group in range(6):
        eligible = sorted(
            (r["duration"], k, r)
            for k, r in raw["samples"].items()
            if r["component"] == group
        )
        require(len(eligible) >= 2, "FalAR group")
        for _, k, r in eligible[:2]:
            require(
                digest(fala.DATA / "clips" / (k + ".wav")) == r["sha256"],
                "Audio changed",
            )
            selected.append({"id": k, **r})
    return {"lecture": clips, "falar": selected}


def pin():
    return {
        **environment(WHEEL, SHA, ("whisper-base", "tesseract-fast")),
        "sample": sample(),
        "manifest": digest(ocw.MANIFEST),
        "falar": digest(fala.INPUTS),
        "prompts": PROMPTS,
        "indices": INDICES,
        "policy": POLICY,
        "case_seconds": CASE,
        "files": {
            f: digest(HERE / f)
            for f in (
                "falar_audio.py",
                "falar_inventory.py",
                "falar_score.py",
                "ocw_packets.py",
                "ocw_score.py",
                "ocw.py",
            )
        },
        "design": "Diagnostic on known recordings. Two shortest clips in each of six FalAR groups, four evenly spaced MIT lecture segments. Alternate instruction order and compare forced Portuguese vs automatic detection on FalAR and isolated vs video speech with English hint on MIT. Fixed decoding. Preview plus ask per trial. Seal first, then compare to wrd and WebVTT cues starting in each source interval. Pooled word edit rate based on word tokens ignoring case, missing output counts deletions. Compare speech, screen text and reciprocal rank fusion via first caption with four tokens per 30s local bin. Verify segment and sample clocks. No promotion.",
    }


def jobs(spec):
    for corpus, sources in spec["sample"].items():
        for i, s in enumerate(sources):
            video = corpus == "lecture"
            path = (
                ocw.BASE / "clips" / s["file"]
                if video
                else fala.DATA / "clips" / (s["id"] + ".wav")
            )
            arms = ["video", "speech"] if video else ["auto", "hint"]
            if i % 2:
                arms.reverse()
            for arm in arms:
                opts = {"speech_decoding": "fixed"}
                if arm == "video":
                    opts.update(
                        video_seconds=300, video_sampling="uniform", ocr_language="en"
                    )
                for lang in ("pt", "en") if i % 2 else ("en", "pt"):
                    prompts = spec["prompts"][arm][lang]
                    yield [corpus, i, arm, lang], path, prompts[i % len(prompts)], opts


async def run(spec):
    require(spec == json.loads(PLAN.read_text()), "Plan")
    events = WORK / "events"
    require(not events.exists(), "Existing predictions")
    hashes = {}
    with observe(events):
        async with connect({}, [str(HERE.parent), "private_media_marker"]) as client:
            for key, path, prompt, inputs in jobs(spec):
                async with asyncio.timeout(CASE):
                    row = await query(client, prompt, path, inputs, POLICY, CASE)
                name = "-".join(map(str, key)) + ".json"
                save(WORK / name, {"key": key, "input": digest(path), **row})
                hashes[name] = digest(WORK / name)
                print(name, flush=True)
    counts = Counter(events.read_text().splitlines())
    require(
        set(counts) == {"started", "worker", "server"}
        and counts["started"] == counts["worker"] + 1
        and counts["server"] == 1
        and spec == pin(),
        "Observer or drift",
    )
    save(
        WORK / "commit.json", {"plan": digest(PLAN), "events": counts, "files": hashes}
    )


if __name__ == "__main__":
    spec = pin()
    if sys.argv[1:] == ["pin"]:
        save(PLAN, spec)
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run(spec))
