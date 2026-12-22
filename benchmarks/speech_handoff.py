"""Diagnostic client-side escalation only on an explicit speech repetition refusal."""

import asyncio
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import coraa
import falar_score
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from speech_loops import segments

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.speech_quality import rapid_repetition

BASE, SMALL = "whisper-base", "whisper-small"
ROOT = coraa.ROOT / "handoff"
POLICY = {**coraa.POLICY, "max_seconds": 45}


def read(path):
    return json.loads(path.read_text())


def archived():
    baseline = HERE / "results/m01-coraa.json"
    manifest = coraa.WORK / "sealed.json"
    require(digest(manifest) == read(baseline)["sealed"], "Speech evidence")
    hashes = read(manifest)["hashes"]
    records = {}
    flags = []
    controls = []
    for key in sorted(coraa.index()):
        rows = {}
        for model in (BASE, SMALL):
            path = coraa.WORK / f"{model}-{key}.json"
            require(digest(path) == hashes[path.name], "Prior prediction")
            rows[model] = read(path)
        require(rows[BASE]["sha256"] == rows[SMALL]["sha256"], "Inconsistent samples")
        records[key] = rows
        base = rows[BASE]["rows"]["fixed"]
        if "segments" in base:
            (flags if rapid_repetition(segments(base)) else controls).append(key)
    require(len(flags) == 8, "Prior flags")
    return records, flags + controls[:8]


async def attempt(client, token, model, pin):
    excluded = SMALL if model == BASE else BASE
    req = {
        "capabilities": ["transcribe"],
        "file_ref": token,
        "language": "pt",
        "inputs": {"speech_decoding": "fixed", "speech_repetition_guard": True},
        "policy": {**POLICY, "exclude_models": [excluded]},
    }
    plan = await call(client, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"]["graph"][0]["provider"]["id"] == model,
        "Selection",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    ex = out["execution"]
    require(
        ex["steps_used"] == 1
        and not ex["generative_calls"]
        and elapsed <= POLICY["max_seconds"],
        "Cost",
    )
    if out["status"] == "abstain":
        require(
            out["failure_trace"]["code"] == "speech_repetition"
            and not out.get("result")
            and not out.get("evidence"),
            "Unsafe handoff",
        )
        return {"refused": True, "seconds": elapsed}
    require(
        out["status"] == "ok" and out["result_evidence"] and ex["models_loaded"] == 1,
        "Decode",
    )
    op = out["operations"][0]["provenance"]
    require(
        op["model"] == model
        and op["revision"] == pin["models"][model]
        and op["speech_repetition_guard"]
        and op["speech_decoding"] == "fixed",
        "Provenance",
    )
    return {
        "refused": False,
        "seconds": elapsed,
        "segments": [
            [s[k] for k in ("start", "end", "text")] for s in out["result"]["segments"]
        ],
    }


async def run():
    verify()
    records, keys = archived()
    ROOT.mkdir()
    with coraa.isolated(BASE) as home, ZipFile(coraa.ZIP) as archive:
        (home / "models" / SMALL).symlink_to(
            (coraa.MODELS[SMALL] / "models" / SMALL).resolve(strict=True)
        )
        models = {name: verify_artifacts(name)["revision"] for name in (BASE, SMALL)}
        pin = {
            "protocol": LOCK,
            "adapter": digest(Path(__file__)),
            "engine": fingerprint(),
            "isolation": network(),
            "models": models,
            "archive": digest(HERE / "results/m01-coraa.json"),
            "policy_per_call": POLICY,
            "partition": seal(keys),
            "scope": "Known CORAA clips only. All eight prior fixed Base repetition flags and first eight nonempty unflagged controls by sorted key. Separate client requests, at most two steps and 90 seconds of inference. Only speech_repetition permits escalation. Simulated full-corpus costs sum archived analysis durations. No activation or independent accuracy claim.",
        }
        (ROOT / "plan.json").write_text(json.dumps(pin))
        names = coraa.index()
        hashes = {}
        async with server() as (client, _):
            for i, key in enumerate(keys):
                path = home / "segment.wav"
                raw = archive.read(names[key][0])
                require(
                    hashlib.sha256(raw).hexdigest() == records[key][BASE]["sha256"],
                    "Audio changed",
                )
                path.write_bytes(raw)
                token = grant(path, ttl=180)["file_ref"]
                try:
                    rows = [await attempt(client, token, BASE, pin)]
                    if rows[0]["refused"]:
                        rows.append(await attempt(client, token, SMALL, pin))
                finally:
                    revoke(token)
                target = ROOT / f"{key}.json"
                target.write_text(json.dumps(rows, allow_nan=False))
                hashes[key] = digest(target)
                print(i + 1, file=sys.stderr, flush=True)
        require(
            pin["engine"] == fingerprint() and pin["isolation"] == network(), "Drift"
        )
        (ROOT / "seal").write_text(
            json.dumps(
                {"plan": digest(ROOT / "plan.json"), "files": hashes}, sort_keys=True
            )
        )


def score():
    records, keys = archived()
    pin = read(ROOT / "plan.json")
    receipt = read(ROOT / "seal")
    require(
        pin["adapter"] == digest(Path(__file__))
        and pin["partition"] == seal(keys)
        and digest(ROOT / "plan.json") == receipt["plan"]
        and set(receipt["files"]) == set(keys),
        "Seal",
    )
    refs = coraa.index(labels=True)
    live = Counter()
    for key in keys:
        f = ROOT / f"{key}.json"
        require(receipt["files"][key] == digest(f), "Measurement")
        rows = read(f)
        charge = sum(v["seconds"] for v in rows)
        require(len(rows) == 1 + rows[0]["refused"] and charge <= 90, "Shared cap")
        result = rows[-1]
        parts = segments(result) if "segments" in result else []
        method = SMALL if len(rows) > 1 else BASE
        expected = records[key][method]["rows"]["fixed"]
        metric = falar_score.measure(refs[key], parts)
        live.update(
            cases=1,
            requests=len(rows),
            seconds=charge,
            escalated=len(rows) > 1,
            remained_abstained=result["refused"],
            same_as_archived=result.get("segments") == expected.get("segments"),
            words=metric["words"],
            edits=metric["edits"],
        )
        if len(rows) > 1:
            live.update(
                rescue_words=metric["words"],
                rescue_edits=metric["edits"],
                improved_over_silence=metric["edits"] < metric["words"],
                worse_than_silence=metric["edits"] > metric["words"],
            )
    methods = {}
    for name in ("base", "guarded", "escalation", "small", "adaptive"):
        c = Counter()
        for key, row in records.items():
            first = row[SMALL if name == "small" else BASE]["rows"][
                "adaptive" if name == "adaptive" else "fixed"
            ]
            calls = [first]
            parts = segments(first) if "segments" in first else []
            if name in ("guarded", "escalation") and rapid_repetition(parts):
                parts = []
                if name == "escalation":
                    second = row[SMALL]["rows"]["fixed"]
                    calls.append(second)
                    if "segments" in second and not rapid_repetition(segments(second)):
                        parts = segments(second)
            metric = falar_score.measure(refs[key], parts)
            c.update(
                accepted=bool(parts),
                words=metric["words"],
                edits=metric["edits"],
                calls=len(calls),
                seconds=sum(r["seconds"] for r in calls),
                over_budget=any(r["seconds"] > 45 for r in calls),
            )
        c["wer"] = c["edits"] / c["words"]
        methods[name] = c
    return {
        "receipt": pin,
        "sealed": digest(ROOT / "seal"),
        "live": live,
        "replay": methods,
    }


if __name__ == "__main__":
    if len(sys.argv) == 1:
        asyncio.run(run())
    print(json.dumps(score(), indent=2, allow_nan=False))
