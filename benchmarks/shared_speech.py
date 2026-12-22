"""Measure evidence reuse against two independent calls for the same deliverables."""

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import coraa
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from falar_mcp import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "shared-speech-plan.json"
ROOT = coraa.ROOT / "shared-speech"
MODEL = "whisper-base"
QUERY = "que"
CAPS = ["transcribe", "literal"]
PROMPTS = [
    "Transcreve o áudio em português e procura a expressão literal 'que' na fala",
    "Transcribe the Portuguese audio and find the literal expression 'que' in the spoken transcript",
]
POLICY = {**coraa.POLICY, "max_steps": 3}


def sample():
    entries = sorted(coraa.index().items())
    excluded = entries[0][1][1]
    selected = {}
    for key, (_, recording) in entries:
        if recording != excluded:
            selected.setdefault(recording, key)
    require(len(selected) == 66, "Recordings")
    return list(selected.values())[:24]


def freeze():
    verify()
    files = sample()
    with coraa.ZIP.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    require(
        os.getenv("MODEL_POOL_CONSUMER") == "speech-share" and checksum == coraa.SHA,
        "Source",
    )
    model = verify_artifacts(MODEL)
    require(model["status"] == "ok", "Speech model")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "isolation": network(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "coraa.py",
                "falar_mcp.py",
                "falar_score.py",
                "check.py",
                "disconnected_trial.py",
                "paired.py",
                "shared_speech_score.py",
            )
        },
        "archive": coraa.SHA,
        "metadata": coraa.LIST,
        "sample": seal(files),
        "n": len(files),
        "model": MODEL,
        "revision": model["revision"],
        "policy": POLICY,
        "case_seconds": 600,
        "prompts": PROMPTS,
        "query": QUERY,
        "method": "Diagnostic on known European Portuguese CORAA data. Exclude first pilot recording. First 24 distinct recording prefixes in clip hash order, one clip each. Compare joint transcription and literal search against two independent calls, alternating arm order. Same total limit of three steps and 90 seconds across calls in either arm, split into one and two steps and 45 seconds each. No retries. Include failed cases. Compare transcript, occurrences and timestamps, elapsed time, memory, steps, loads. Validate budget denial on every clip. CLI and PT/EN ask every eighth. Score reference errors only after sealing. Case-sensitive substring counts, no word boundary or meaning inferred. No independent quality claim.",
    }


def extract(out, caps, pin):
    ex = out["execution"]
    require(not ex["generative_calls"], "Generation")
    if out["status"] != "ok":
        require(not out.get("result"), "Failure output")
        return {"error": out.get("error", {}).get("code", out["status"])}
    result = out["result"] if len(caps) > 1 else {caps[0]: out["result"]}
    steps = CAPS if "literal" in caps else CAPS[:1]
    origin = out["operations"][0]["provenance"]
    trace = out["result_evidence"]
    require(
        ex["steps"] == steps
        and ex["steps_used"] == len(steps)
        and ex["models_loaded"] == 1
        and origin["model"] == MODEL
        and origin["revision"] == pin["revision"]
        and origin["speech_decoding"] == "adaptive"
        and set(trace) == set(caps)
        and out["evidence"][0]["capability"] == "transcribe"
        and all(out["evidence"][0]["id"] in trace[k] for k in caps),
        "Trace",
    )
    row = {"loads": 1, "steps": len(steps), "peak": ex["peak_tree_rss_kib"]}
    if "transcribe" in caps:
        r = result["transcribe"]
        require(
            r["language"] == "pt"
            and any(c.isalnum() for s in r["segments"] for c in s["text"]),
            "Empty speech",
        )
        row["segments"] = [
            {k: s[k] for k in ("start", "end", "text")} for s in r["segments"]
        ]
    if "literal" in caps:
        r = result["literal"]
        require(
            r["case_sensitive"]
            and not r["truncated"]
            and len(r["matches"]) == r["count"]
            and out["evidence"][0]["id"] in out["evidence"][-1]["depends_on"],
            "Evidence",
        )
        row["locations"] = [
            [m["at"] if "at" in m else m["page"]["start"], m["line"], m["column"]]
            for m in r["matches"]
        ]
    return row


async def process(client, token, i, pin):
    args = {
        "file_ref": token,
        "policy": POLICY,
        "inputs": {"query": QUERY, "speech_decoding": "adaptive"},
    }
    base = {**args, "language": "pt", "capabilities": CAPS}
    denied = await call(
        client, "analyze", {"request": {**base, "policy": {**POLICY, "max_steps": 1}}}
    )
    require(
        denied["error"]["code"] == "step_budget"
        and not denied.get("result")
        and not denied["execution"]["steps"]
        and not denied["execution"]["models_loaded"]
        and not denied["execution"]["generative_calls"],
        "Budget denial",
    )
    rows = {}
    order = [CAPS, CAPS[:1], CAPS[1:]] if i % 2 == 0 else [CAPS[:1], CAPS[1:], CAPS]
    for caps in order:
        req = {**base, "capabilities": caps}
        if len(caps) == 1:
            req["policy"] = {
                **POLICY,
                "max_seconds": 45,
                "max_steps": 1 if caps == CAPS[:1] else 2,
            }
        pre = await call(client, "preview", {"request": req})
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and [n["capability"] for n in pre["planning"]["graph"]]
            == (CAPS if "literal" in caps else CAPS[:1]),
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        row = extract(out, caps, pin)
        rows["joint" if len(caps) > 1 else caps[0]] = {**row, "seconds": elapsed}
    if i % 8 == 0:
        results = [
            await call(
                client, "ask", {**args, "instruction": q, "presentation": "diagnostic"}
            )
            for q in PROMPTS
        ]
        results.append(await asyncio.to_thread(cli, base))
        parity = []
        for other in results:
            actual = extract(other, CAPS, pin)
            parity.append(
                "error" not in actual
                and all(
                    actual.get(k) == rows["joint"].get(k)
                    for k in ("segments", "locations")
                )
            )
        rows["parity"] = parity
    return rows


async def run(home, pin):
    ROOT.mkdir()
    files = {}
    source = coraa.index()
    with ZipFile(coraa.ZIP) as archive:
        async with server() as (client, _):
            for i, key in enumerate(sample()):
                start = time.monotonic()
                path = home / "segment.wav"
                path.write_bytes(archive.read(source[key][0]))
                token = grant(path, ttl=600)["file_ref"]
                try:
                    row = await process(client, token, i, pin)
                finally:
                    revoke(token)
                row["elapsed"] = time.monotonic() - start
                require(row["elapsed"] < pin["case_seconds"], "Timeout")
                f = ROOT / f"{key}.json"
                with f.open("x") as stream:
                    json.dump(row, stream, allow_nan=False)
                files[f.name] = digest(f)
                print(i + 1, flush=True)
    require(pin == freeze(), "Drift")
    with (ROOT / "seal").open("x") as stream:
        json.dump({"plan": digest(PLAN), "files": files}, stream, sort_keys=True)


if __name__ == "__main__":
    with coraa.isolated(MODEL) as home:
        pin = freeze()
        if sys.argv[1] == "plan":
            print(json.dumps(pin, indent=2))
        else:
            require(
                sys.argv[1] == "run" and pin == json.loads(PLAN.read_text()), "Plan"
            )
            asyncio.run(run(home, pin))
