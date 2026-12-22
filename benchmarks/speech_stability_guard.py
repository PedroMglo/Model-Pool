"""Check whether the anomalous stable transcript can reach a dependent search."""

import asyncio
import json
from pathlib import Path
from zipfile import ZipFile

import shared_speech as study
import shared_speech_score as score
from check import HERE, LOCK, call, digest, require, server
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.speech_quality import rapid_repetition


async def run():
    data = score.score()
    original = HERE / "results/shared-speech.json"
    previous = HERE / "results/speech-stability.json"
    pin = score.read(previous)
    require(
        data == score.read(original) and pin["source"] == digest(original), "Original"
    )
    changed = []
    for key in study.sample():
        row = score.read(study.ROOT / f"{key}.json")
        if row["joint"]["segments"] != row["transcribe"]["segments"]:
            changed.append(key)
    (key,) = changed
    filename = study.coraa.index()[key][0]
    outputs = []
    with study.coraa.isolated(study.MODEL) as home, ZipFile(study.coraa.ZIP) as archive:
        require(
            fingerprint() == pin["engine"] and network() == pin["isolation"], "Engine"
        )
        f = home / "segment.wav"
        f.write_bytes(archive.read(filename))
        async with server() as (client, _):
            token = grant(f, ttl=600)["file_ref"]
            try:
                for caps, guard in [
                    (study.CAPS, False),
                    (study.CAPS, True),
                    (["literal"], True),
                    (["transcribe"], True),
                ]:
                    req = {
                        "file_ref": token,
                        "language": "pt",
                        "capabilities": caps,
                        "inputs": {
                            "query": study.QUERY,
                            "speech_decoding": "fixed",
                            "speech_repetition_guard": guard,
                        },
                        "policy": study.POLICY,
                    }
                    pre = await call(client, "preview", {"request": req})
                    require(
                        bool(pre["planning"]["graph"][0].get("speech_repetition_guard"))
                        == guard,
                        "Preview",
                    )
                    out = await call(client, "analyze", {"request": req})
                    require(not out["execution"]["generative_calls"], "Generation")
                    item = {
                        "requested": caps,
                        "guard": guard,
                        "status": out["status"],
                        "error": (out.get("error") or {}).get("code"),
                        "returned": bool(out.get("result")),
                        "evidence": bool(out.get("evidence")),
                    }
                    if out["status"] == "ok" and "transcribe" in caps:
                        value = out["result"]
                        segments = (value["transcribe"] if len(caps) > 1 else value)[
                            "segments"
                        ]
                        item.update(
                            segments=len(segments),
                            loop=rapid_repetition(segments),
                            **score.falar_score.measure(
                                study.coraa.index(labels=True)[key], segments
                            ),
                        )
                    outputs.append(item)
            finally:
                revoke(token)
    return {
        "protocol": LOCK,
        "source": digest(previous),
        "adapter": digest(Path(__file__)),
        "engine": pin["engine"],
        "cases": outputs,
        "scope": "Diagnostic repeated clip with fixed decoding only. No independence, no estimate of false rejection.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
