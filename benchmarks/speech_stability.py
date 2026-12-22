"""Reproduce the observed transcript drift without changing the paired study."""

import asyncio
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import shared_speech as study
import shared_speech_score as score
from check import HERE, LOCK, call, digest, require, server
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke


async def run():
    data = score.score()
    original = HERE / "results/shared-speech.json"
    require(data == score.read(original), "Source drift")
    storage = study.ROOT
    changed = []
    for key in study.sample():
        record = score.read(storage / f"{key}.json")
        if record["joint"]["segments"] != record["transcribe"]["segments"]:
            changed.append(key)
    require(len(changed) == 1, "Observed variation")
    key = changed[0]
    pin = data["receipt"]
    filename = study.coraa.index()[key][0]
    stats = {}
    checks = []
    isolated = network()
    with study.coraa.isolated(study.MODEL) as home, ZipFile(study.coraa.ZIP) as archive:
        engine = fingerprint()
        require(
            study.verify_artifacts(study.MODEL)["revision"] == pin["revision"],
            "Provider",
        )
        f = home / "segment.wav"
        f.write_bytes(archive.read(filename))
        async with server() as (client, _):
            token = grant(f, ttl=600)["file_ref"]
            try:
                for i in range(4):
                    for mode in (
                        ["adaptive", "fixed"] if i % 2 == 0 else ["fixed", "adaptive"]
                    ):
                        order = (
                            ["joint", "transcribe"]
                            if i < 2
                            else ["transcribe", "joint"]
                        )
                        for arm in order:
                            req = {
                                "file_ref": token,
                                "language": "pt",
                                "capabilities": study.CAPS
                                if arm == "joint"
                                else study.CAPS[:1],
                                "inputs": {
                                    "query": study.QUERY,
                                    "speech_decoding": mode,
                                },
                                "policy": study.POLICY,
                            }
                            out = await call(client, "analyze", {"request": req})
                            ex = out["execution"]
                            require(
                                out["status"] == "ok"
                                and not ex["generative_calls"]
                                and ex["models_loaded"] == 1
                                and ex["steps"] == req["capabilities"]
                                and out["operations"][0]["provenance"][
                                    "speech_decoding"
                                ]
                                == mode
                                and out["result_evidence"].get("transcribe"),
                                "Route",
                            )
                            value = out["result"]
                            segments = (
                                value["transcribe"] if arm == "joint" else value
                            )["segments"]
                            require(
                                segments
                                and any(
                                    c.isalnum() for s in segments for c in s["text"]
                                ),
                                "Empty speech",
                            )
                            if arm == "joint":
                                require(
                                    len(score.locations(segments))
                                    == value["literal"]["count"],
                                    "Search",
                                )
                            checks.append(
                                (mode, arm, seal(segments), ex["elapsed_ms"], segments)
                            )
            finally:
                revoke(token)
        require(fingerprint() == engine and network() == isolated, "Environment drift")
    ref = study.coraa.index(labels=True)[key]
    for mode in ("adaptive", "fixed"):
        rows = [r for r in checks if r[0] == mode]
        identities = list(dict.fromkeys(r[2] for r in rows))
        stats[mode] = {
            "distinct": len(identities),
            "calls": [
                {
                    "arm": arm,
                    "variant": identities.index(signature),
                    "elapsed_ms": elapsed,
                    "edits": score.falar_score.measure(ref, segments)["edits"],
                }
                for _, arm, signature, elapsed, segments in rows
            ],
            "matched_pairs": sum(
                a[2] == b[2] for a, b in zip(rows[::2], rows[1::2], strict=True)
            ),
            "by_arm": dict(Counter(r[1] for r in rows)),
        }
    return {
        "protocol": LOCK,
        "source": digest(original),
        "adapter": digest(Path(__file__)),
        "engine": engine,
        "isolation": isolated,
        "scope": "Post hoc. Only the clip with observed variation. Four paired repetitions per decoding mode. Identical request limits. No independent quality estimate.",
        "results": stats,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
