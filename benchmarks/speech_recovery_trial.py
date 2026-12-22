"""Known CORAA clips. Verify the in-engine recovery path over real stdio."""

import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import coraa
import falar_score
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from falar_mcp import cli
from shared_speech import CAPS, POLICY, PROMPTS, QUERY
from shared_speech_score import locations
from speech_handoff import BASE, SMALL, archived, read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

ROOT = coraa.ROOT / "recovery-engine"
INPUTS = {
    "query": QUERY,
    "speech_decoding": "fixed",
    "speech_repetition_guard": True,
    "speech_recovery": "pt_small",
}
DENIALS = [
    ({"max_steps": 2}, "step_budget"),
    ({"exclude_models": [SMALL]}, "model_excluded"),
    ({"exclude_models": [BASE]}, "model_excluded"),
    ({"max_mib": 256}, "resource_budget"),
    ({"risk": "critical"}, "independent_verification_unavailable"),
]


def extract(out, models):
    require(out["status"] == "ok", out.get("error", {}).get("code", "Unsuccessful"))
    ex = out["execution"]
    recovery = ex["speech_recovery"]
    attempts = recovery["attempts"]
    names = [a["model"] for a in attempts]
    require(
        names in ([BASE], [BASE, SMALL])
        and recovery["decision"] == ("recovered" if len(names) == 2 else "not_needed")
        and [a["error"] for a in attempts]
        == ["speech_repetition"] * (len(names) - 1) + [None]
        and all(
            a["revision"] == models[a["model"]] and a["peak_tree_rss_kib"] > 0
            for a in attempts
        )
        and ex["models_loaded"] == len(names)
        and ex["steps"] == ["transcribe"] * len(names) + ["literal"]
        and ex["steps_used"] == len(names) + 1
        and not ex["generative_calls"]
        and ex["peak_tree_rss_kib"] == max(a["peak_tree_rss_kib"] for a in attempts)
        and ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Cost or provenance",
    )
    speech, search = out["evidence"]
    accepted = speech["id"]
    require(
        speech["capability"] == "transcribe"
        and search["depends_on"] == [accepted]
        and out["result_evidence"]
        == {"transcribe": [accepted], "literal": [accepted, search["id"]]}
        and all("result" not in op for op in out["operations"] if op.get("error")),
        "Unsafe evidence",
    )
    provenance = next(
        op["provenance"]
        for op in out["operations"]
        if op["capability"] == "transcribe" and not op.get("error")
    )
    require(
        provenance["model"] == names[-1]
        and provenance["revision"] == models[names[-1]]
        and provenance["speech_decoding"] == "fixed"
        and provenance["speech_repetition_guard"],
        "Winning model",
    )
    transcript = out["result"]["transcribe"]
    segments = transcript["segments"]
    require(
        transcript["language"] == "pt"
        and any(c.isalnum() for s in segments for c in s["text"]),
        "Empty speech",
    )
    literal = out["result"]["literal"]
    hits = [
        [m["at"] if "at" in m else m["page"]["start"], m["line"], m["column"]]
        for m in literal["matches"]
    ]
    require(
        literal["case_sensitive"]
        and not literal["truncated"]
        and literal["count"] == len(hits)
        and hits == locations(segments),
        "Literal search",
    )
    return {
        "segments": [[s[k] for k in ("start", "end", "text")] for s in segments],
        "locations": hits,
        "attempts": attempts,
        "steps": ex["steps_used"],
        "peak": ex["peak_tree_rss_kib"],
    }


async def exercise(client, token, i, models):
    args = {"file_ref": token, "policy": POLICY, "inputs": INPUTS}
    req = {**args, "language": "pt", "capabilities": CAPS if i % 2 == 0 else CAPS[::-1]}
    preview = await call(client, "preview", {"request": req})
    plan = preview["planning"]
    require(
        not preview["execution"]["steps"]
        and plan["speech_recovery"]["review_fits_steps"]
        and [
            n["provider"]["id"]
            for n in plan["graph"]
            if n["capability"] == "transcribe"
        ]
        == [BASE, SMALL]
        and plan["cost_review"]["required_steps"] == 2
        and "speech:review" in plan["cost_review"]["conditional"],
        "Preview",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    require(elapsed <= POLICY["max_seconds"], "Deadline")
    row = {**extract(out, models), "seconds": elapsed}
    if i in (0, 8):
        others = [
            await call(
                client, "ask", {**args, "instruction": q, "presentation": "diagnostic"}
            )
            for q in PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        row["parity"] = []
        for other in others:
            actual = extract(other, models)
            row["parity"].append(
                all(actual[k] == row[k] for k in ("segments", "locations", "steps"))
            )
    if i == 0:
        row["denials"] = []
        for j, (policy, reason) in enumerate(DENIALS):
            out = await call(
                client, "analyze", {"request": {**req, "policy": {**POLICY, **policy}}}
            )
            ex = out["execution"]
            require(
                not out.get("result")
                and not out.get("evidence")
                and not ex["generative_calls"],
                "Leak",
            )
            if j < 2:
                require(
                    out["status"] == "abstain"
                    and out["error"]["code"] == "speech_repetition"
                    and ex["models_loaded"] == 1
                    and ex["speech_recovery"]["decision"] == "skipped"
                    and ex["speech_recovery"]["reason"] == reason,
                    "Retry should be blocked",
                )
            else:
                require(out["error"]["code"] == reason and not ex["steps"], "Admission")
            row["denials"].append(reason)
    return row


async def run():
    verify()
    records, keys = archived()
    ROOT.mkdir()
    with coraa.isolated(BASE) as home, ZipFile(coraa.ZIP) as archive:
        (home / "models" / SMALL).symlink_to(
            (coraa.MODELS[SMALL] / "models" / SMALL).resolve(strict=True)
        )
        models = {n: verify_artifacts(n)["revision"] for n in (BASE, SMALL)}
        pin = {
            "protocol": LOCK,
            "adapter": digest(Path(__file__)),
            "engine": fingerprint(),
            "models": models,
            "isolation": network(),
            "partition": seal(keys),
            "archive": digest(HERE / "results/m01-coraa.json"),
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "shared_speech.py",
                    "shared_speech_score.py",
                    "speech_handoff.py",
                    "falar_mcp.py",
                    "coraa.py",
                    "check.py",
                    "falar_score.py",
                )
            },
            "inputs": INPUTS,
            "policy": POLICY,
            "scope": "Diagnostic only. Eight known CORAA Base fixed flags then eight controls from speech_handoff. Alternate requested order. Time one joint MCP analysis per case. Check CLI and bilingual ask separately on first flag and first control, plus five negative controls. First flag piloted. No promotion.",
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
                token = grant(path, ttl=900)["file_ref"]
                try:
                    row = await exercise(client, token, i, models)
                finally:
                    revoke(token)
                target = ROOT / f"{key}.json"
                target.write_text(json.dumps(row, allow_nan=False))
                hashes[key] = digest(target)
                print("case", i + 1, flush=True, file=sys.stderr)
        require(
            pin["engine"] == fingerprint() and pin["isolation"] == network(), "Drift"
        )
        (ROOT / "seal").write_text(
            json.dumps(
                {"plan": digest(ROOT / "plan.json"), "files": hashes}, sort_keys=True
            )
        )


def score():
    verify()
    records, keys = archived()
    pin = read(ROOT / "plan.json")
    receipt = read(ROOT / "seal")
    require(
        pin["adapter"] == digest(Path(__file__))
        and pin["protocol"] == LOCK
        and pin["partition"] == seal(keys)
        and receipt["plan"] == digest(ROOT / "plan.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and set(receipt["files"]) == set(keys),
        "Seal",
    )
    refs = coraa.index(labels=True)
    rows = []
    for i, key in enumerate(keys):
        path = ROOT / f"{key}.json"
        require(digest(path) == receipt["files"][key], "Prediction changed")
        row = read(path)
        segments = [
            dict(zip(("start", "end", "text"), s, strict=True)) for s in row["segments"]
        ]
        metric = falar_score.measure(refs[key], segments)
        model = row["attempts"][-1]["model"]
        rows.append(
            {
                "flagged": i < 8,
                "model": model,
                "same_archive": records[key][model]["rows"]["fixed"]["segments"]
                == row["segments"],
                "words": metric["words"],
                "edits": metric["edits"],
                "hits": len(row["locations"]),
                **{
                    k: row[k]
                    for k in ("steps", "seconds", "peak", "parity", "denials")
                    if k in row
                },
            }
        )
    return {"receipt": pin, "sealed": digest(ROOT / "seal"), "cases": rows}


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        require(sys.argv[1:] == ["score"], "Expected run or score")
        print(json.dumps(score(), indent=2, allow_nan=False))
