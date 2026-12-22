"""Run one lecture in bounded segments. No reference transcript enters inference."""

import asyncio
import json
import sys
import time
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from ocw_packets import BASE, VIDEO
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

MANIFEST = HERE / "ocw-packets.json"
PLAN = HERE / "ocw-plan.json"
WORK = BASE / "predictions"
MODES = ["adaptive", "uniform"]
PROMPTS = ["Análise de vídeo com fala em inglês", "Video analysis with English speech"]
POLICY = {
    "max_seconds": 120,
    "max_mib": 4096,
    "max_threads": 2,
    "max_steps": 4,
    "exclude": ["detect_objects"],
}
LIMIT = 1200


def receipt():
    verify()
    files = json.loads(MANIFEST.read_text())
    require(
        files["protocol"] == LOCK
        and files["original"] == VIDEO
        and files["adapter"] == digest(HERE / "ocw_packets.py"),
        "Inventory",
    )
    for clip in files["clips"]:
        require(
            digest(BASE / "clips" / clip["file"]) == clip["sha256"]
            and max(clip[k]["drift"] for k in ("v", "a")) < 0.00001
            and abs(clip["a"]["offset"] - clip["v"]["offset"]) < 0.001,
            "Timeline",
        )
    models = {}
    for name in ("tesseract-fast", "whisper-base"):
        row = verify_artifacts(name)
        require(row["status"] == "ok", "Model")
        models[name] = row["revision"]
    return {
        "protocol": LOCK,
        "manifest": digest(MANIFEST),
        "models": models,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "olm_review.py", "ocw_score.py", "falar_score.py")
        },
        "modes": MODES,
        "policy": POLICY,
        "prompts": PROMPTS,
        "case_seconds": LIMIT,
        "clock": "Reconstruct stream times separately from packet offsets. Consecutive non-overlapping 30s bins. One query per bin, first official caption by start time with at least four tokens. Include short tail. No overlap exclusion.",
        "metrics": "English WER over the concatenated sequence. BM25 on speech, OCR or reciprocal rank fusion k=60. Only positive scores. Hit@1, Hit@5 and absolute bin-start error when ranked. Diagnostics only. One lecture. No adaptation.",
        "audit": "Preview and analyze every mode per clip. Ask PT/EN and CLI first and last. Speech decoding fixed. No object detector. Paired order alternates. Score after sealing both tracks.",
    }


async def measure(client, token, mode, audit):
    base = {
        "file_ref": token,
        "policy": POLICY,
        "inputs": {
            "video_seconds": 300,
            "video_sampling": mode,
            "speech_decoding": "fixed",
            "ocr_language": "en",
        },
    }
    req = dict(base, language="en", capabilities=["analyze_video"])
    plan = await call(client, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"]["graph"][0]["video_sampling"] == mode,
        "Preview",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    ex = out["execution"]
    require(not ex["generative_calls"], "Unexpected generation")
    result = out.get("result") or {}
    if result:
        require(
            out["result_evidence"]
            and ex["steps"] == ["analyze_video"]
            and result["sampling"]["mode"] == mode
            and not result["truncated"],
            "Trace",
        )
        evidence = out["evidence"][-1]
        prov = evidence["provenance"]
        require(
            set(prov["components"]) <= {"ocr", "transcribe"}
            and prov["video_sampling"] == mode
            and evidence["location"]["intervals"]
            == [[s["start"], s["end"]] for s in result["transcribed"]],
            "Evidence",
        )
    parity = []
    if audit:
        for prompt in PROMPTS:
            other = await call(
                client, "ask", dict(base, instruction=prompt, presentation="diagnostic")
            )
            parity.append(
                bool(
                    result
                    and other["status"] == out["status"]
                    and other.get("result") == result
                )
            )
        other = await asyncio.to_thread(cli, req)
        parity.append(
            bool(
                result
                and other["status"] == out["status"]
                and other.get("result") == result
            )
        )
    return {
        "status": out["status"],
        "error": (out.get("error") or {}).get("code"),
        "result": result,
        "seconds": elapsed,
        "parity": parity,
        "peak": ex["peak_tree_rss_kib"],
    }


async def run():
    start = time.monotonic()
    pin = receipt()
    require(pin == json.loads(PLAN.read_text()), "Changed plan")
    WORK.mkdir()
    clips = json.loads(MANIFEST.read_text())["clips"]
    files = {}
    async with server() as (client, _):
        caps = (await call(client, "capabilities", {}))["contracts"]
        require(set(caps["analyze_video"]["video_sampling"]) == set(MODES), "Discovery")
        setup = time.monotonic() - start
        for i, clip in enumerate(clips):
            tick = time.monotonic()
            token = grant(BASE / "clips" / clip["file"], ttl=LIMIT)["file_ref"]
            try:
                for mode in MODES[:: (-1 if i % 2 else 1)]:
                    path = WORK / f"{i}-{mode}.json"
                    row = await measure(client, token, mode, i in (0, len(clips) - 1))
                    row["elapsed"] = setup + time.monotonic() - tick
                    require(row["elapsed"] < LIMIT, "Deadline")
                    with path.open("x") as f:
                        json.dump(row, f, allow_nan=False)
                    files[path.name] = digest(path)
            finally:
                revoke(token)
    require(receipt() == pin, "Drift")
    with (WORK / "seal").open("x") as f:
        json.dump({"plan": digest(PLAN), "hashes": files}, f, sort_keys=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        print(json.dumps(receipt(), indent=2))
    else:
        require(sys.argv[1:] == ["predict"], "Mode")
        asyncio.run(run())
