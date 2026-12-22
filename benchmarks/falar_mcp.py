"""M01. Transcribe and search through stdio before reading reference words."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from falar_audio import DATA, INDEX, INPUTS

POLICY = {"max_seconds": 90, "max_threads": 1, "max_mib": 2048, "max_steps": 2}
PROMPTS = {
    "pt": "Transcreve o áudio em português europeu e procura a expressão literal 'não' na fala.",
    "en": "Transcribe the European Portuguese audio and find the literal expression 'não' in the spoken transcript.",
}
QUERY = "não"
JOBS = 2


def receipt():
    from model_pool_mcp.policy import fingerprint
    from model_pool_mcp.provision import verify_artifacts

    verify()
    speech = verify_artifacts("whisper-base")
    require(speech["status"] == "ok", "Speech")
    inputs = json.loads(INPUTS.read_text())
    manifest = json.loads(INDEX.read_text())
    require(
        inputs["inventory"] == digest(INDEX)
        and inputs["adapter"] == digest(HERE / "falar_audio.py")
        and manifest["adapter"] == digest(HERE / "falar_inventory.py")
        and len(inputs["samples"]) == manifest["results"]["test"]["after_joint_screen"],
        "Input mismatch",
    )
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
        "scorer": digest(HERE / "falar_score.py"),
        "inputs": digest(INPUTS),
        "model": speech["revision"],
        "workers": JOBS,
        "prompts": PROMPTS,
        "language": "pt",
        "policy": POLICY,
        "case_seconds": 600,
        "query": QUERY,
        "search": "case-sensitive substring on unmodified segments, counts per clip compared with wrd. FP is surplus occurrences.",
        "scope": "test only. All candidates disjoint from prior sample, with linked groups removed. Empty references excluded from scoring with counts.",
        "comparisons": "isolated ASR and ASR with literal search for every clip. Every tenth clip by hash also via ask PT, EN and CLI.",
    }


def cli(req):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        check=False,
        timeout=105,
    )
    return json.loads(p.stdout)


def extract(out, combined):
    ex = out["execution"]
    require(
        ex["generative_calls"] == 0 and ex["models_loaded"] <= 1, "Unexpected operation"
    )
    row = {
        "status": out["status"],
        "peak": ex.get("peak_tree_rss_kib"),
        "loads": ex["models_loaded"],
    }
    if out["status"] != "ok":
        row["error"] = (out.get("error") or {}).get("code", out["status"])
        return row
    result = out["result"]
    asr = result["transcribe"] if combined else result
    segments = asr["segments"]
    require(
        ex["steps"] == (["transcribe", "literal"] if combined else ["transcribe"])
        and ex["models_loaded"] == 1
        and any(x["text"].strip() for x in segments),
        "Execution",
    )
    if combined:
        search = result["literal"]
        row["count"] = search["count"]
        require(
            search["count"] == sum(s["text"].count(QUERY) for s in segments)
            and not search["truncated"],
            "Literal matching",
        )
    row["segments"] = [{k: s[k] for k in ("start", "end", "text")} for s in segments]
    return row


async def process(session, path, audit, pin):
    from model_pool_mcp.references import grant, revoke

    start = time.monotonic()
    token = grant(path, ttl=pin["case_seconds"])["file_ref"]
    rows = {}
    try:
        for name in ("alone", "joint"):
            combined = name == "joint"
            caps = ["transcribe", "literal"] if combined else ["transcribe"]
            req = {
                "capabilities": caps,
                "inputs": {"query": QUERY} if combined else {},
                "file_ref": token,
                "language": "pt",
                "policy": POLICY,
            }
            plan = await call(session, "preview", {"request": req})
            require(
                plan["status"] == "preview"
                and not plan["execution"]["steps"]
                and plan["planning"]["steps"] == caps,
                "Duplicate preparation",
            )
            t = time.monotonic()
            out = await call(session, "analyze", {"request": req})
            row = extract(out, combined)
            row["seconds"] = time.monotonic() - t
            if row["status"] == "ok":
                require(out["result_evidence"] and out["evidence"], "Trace")
                source = out["operations"][0]["provenance"]
                require(
                    source["model"] == "whisper-base"
                    and source["revision"] == pin["model"],
                    "Provider",
                )
                row["traced"] = True
            rows[name] = row
        if audit:
            for language, prompt in PROMPTS.items():
                answer = await call(
                    session,
                    "ask",
                    {
                        "instruction": prompt,
                        "file_ref": token,
                        "policy": POLICY,
                        "presentation": "diagnostic",
                        "inputs": req["inputs"],
                    },
                )
                rows[language] = extract(answer, True)
            rows["cli"] = extract(await asyncio.to_thread(cli, req), True)
        rows["elapsed"] = time.monotonic() - start
        require(rows["elapsed"] < pin["case_seconds"], "Cost")
        return rows
    finally:
        revoke(token)


async def shard(items, folder, pin):
    from model_pool_mcp.catalog import root
    from model_pool_mcp.policy import fingerprint

    base = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        models = Path(home) / "models"
        models.mkdir()
        (models / "whisper-base").symlink_to(
            (base / "models/whisper-base").resolve(strict=True)
        )
        require(fingerprint() == pin["engine"], "Drift")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                all(k in caps["contracts"] for k in ("transcribe", "literal")),
                "Discovery",
            )
            for i, (code, item) in items:
                path = DATA / "clips" / f"{code}.wav"
                require(digest(path) == item["sha256"], "Audio changed")
                results = await process(session, path, i % 10 == 0, pin)
                with (folder / f"{code}.json").open("x") as f:
                    json.dump(results, f, allow_nan=False)


def execute(args):
    asyncio.run(shard(*args))


def run():
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="asr-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    start = time.monotonic()
    items = list(enumerate(sorted(json.loads(INPUTS.read_text())["samples"].items())))
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(execute, [(items[i::JOBS], folder, pin) for i in range(JOBS)]))
    require(receipt() == pin, "Drift")
    seal = folder / "predictions.json"
    seal.write_text(
        json.dumps(
            {code: digest(folder / f"{code}.json") for _, (code, _) in items},
            sort_keys=True,
        )
    )
    return {"receipt": pin, "sealed": digest(seal), "seconds": time.monotonic() - start}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
