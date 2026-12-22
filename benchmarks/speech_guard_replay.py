"""Confirm refusal handling on previously measured clips. Not fresh accuracy evidence."""

import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import coraa
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from speech_loops import segments

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.speech_quality import rapid_repetition


async def run():
    verify()
    network()
    baseline = HERE / "results/m01-coraa.json"
    previous = json.loads(baseline.read_text())
    manifest = coraa.WORK / "sealed.json"
    require(digest(manifest) == previous["sealed"], "Source")
    hashes = json.loads(manifest.read_text())["hashes"]
    inputs = []
    controls = []
    name = "whisper-base"
    for key, (member, _) in sorted(coraa.index().items()):
        path = coraa.WORK / f"{name}-{key}.json"
        require(digest(path) == hashes[path.name], "Prediction")
        src = json.loads(path.read_text())
        record = src["rows"]["fixed"]
        if "segments" not in record:
            continue
        selected = inputs if rapid_repetition(segments(record)) else controls
        selected.append((member, src["sha256"], record["segments"]))
    require(len(inputs) == 8, "Flags")
    cases = inputs + controls[:8]
    work = coraa.ROOT / "guarded"
    work.mkdir()
    stats = Counter()
    longest = 0
    with coraa.isolated(name) as home, ZipFile(coraa.ZIP) as archive:
        pin = {
            "protocol": LOCK,
            "source": digest(baseline),
            "review": digest(HERE / "results/m01-loops.json"),
            "engine": fingerprint(),
            "policy": coraa.POLICY,
            "adapter": digest(Path(__file__)),
            "inputs": seal([row[1] for row in cases]),
            "scope": "Whisper Base fixed. All eight flags then the first eight nonempty unflagged controls by sorted key. Diagnostic only. No fallback or extra attempt.",
        }
        (work / "plan.json").write_text(json.dumps(pin))
        async with server() as (client, protocol):
            for i, (member, sha, prior) in enumerate(cases):
                start = time.monotonic()
                path = home / "clip.wav"
                path.write_bytes(archive.read(member))
                require(digest(path) == sha, "Clip")
                token = grant(path, ttl=coraa.LIMIT)["file_ref"]
                try:
                    req = {
                        "file_ref": token,
                        "inputs": {
                            "speech_decoding": "fixed",
                            "speech_repetition_guard": True,
                        },
                        "capabilities": ["transcribe"],
                        "language": "pt",
                        "policy": coraa.POLICY,
                    }
                    plan = await call(client, "preview", {"request": req})
                    require(
                        plan["status"] == "preview"
                        and plan["planning"]["graph"][-1]["speech_repetition_guard"]
                        and not plan["execution"]["steps"],
                        "Preview",
                    )
                    out = await call(client, "analyze", {"request": req})
                    ex = out["execution"]
                    require(
                        ex["steps_used"] == 1 and not ex["generative_calls"], "Budget"
                    )
                    stats[out["status"]] += 1
                    if out["status"] == "abstain":
                        require(
                            out["failure_trace"]["code"] == "speech_repetition"
                            and not out.get("result")
                            and not out.get("evidence"),
                            "Refusal",
                        )
                        stats["flags_refused" if i < 8 else "controls_refused"] += 1
                    elif out["status"] == "ok":
                        op = out["operations"][0]["provenance"]
                        require(
                            out["result_evidence"]
                            and op["speech_repetition_guard"]
                            and op["model"] == name
                            and ex["models_loaded"] == 1,
                            "Trace",
                        )
                        current = [
                            [x[k] for k in ("start", "end", "text")]
                            for x in out["result"]["segments"]
                        ]
                        stats["unchanged"] += current == prior
                    else:
                        stats[(out.get("error") or {}).get("code", "unknown")] += 1
                    (work / f"case-{i}.json").write_text(json.dumps(stats))
                finally:
                    revoke(token)
                longest = max(longest, time.monotonic() - start)
    network()
    return {
        "receipt": pin,
        "protocol": protocol,
        "counts": dict(stats),
        "max_case": longest,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
