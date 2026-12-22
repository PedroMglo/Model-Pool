"""Cross-source speech and image controls. Never grant the evaluator's truth to a model."""

import asyncio
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

# Positive and negative versions in each modality use different surface forms.
FIXTURES = [
    (
        "en",
        "The central library is {} today.",
        "Today the central library is {}.",
        "open",
        "closed",
    ),
    (
        "en",
        "The evening train service is {} today.",
        "Today the evening train service is {}.",
        "active",
        "inactive",
    ),
    (
        "pt",
        "A biblioteca municipal está {} hoje.",
        "Hoje a biblioteca municipal está {}.",
        "aberta",
        "fechada",
    ),
    (
        "pt",
        "O serviço de autocarros está {} hoje.",
        "Hoje o serviço de autocarros está {}.",
        "ativo",
        "inativo",
    ),
]
PROMPTS = {"pt": "Verifica a afirmação", "en": "Verify the claim"}
POLICY = {"max_seconds": 90, "max_threads": 2, "max_steps": 8, "max_mib": 3500}
MODELS = ("tesseract-fast", "whisper-base", "mmarco-minilm", "nli-minilm")
DEST = HERE.parent / "artifacts/benchmarks/modality-controls"


def fixtures():
    from PIL import Image, ImageDraw

    files = []
    for i, (lang, speech, notice, yes, no) in enumerate(FIXTURES):
        for j, state in enumerate((yes, no)):
            audio = DEST / f"{i}-{j}.wav"
            image = DEST / f"{i}-{j}.png"
            subprocess.run(
                [
                    "espeak-ng",
                    "-v",
                    "en-us" if lang == "en" else "pt-pt",
                    "-s",
                    "136",
                    "-w",
                    str(audio),
                    speech.format(state),
                ],
                check=True,
                timeout=10,
            )
            sheet = Image.new("RGB", (1920, 200), "white")
            ImageDraw.Draw(sheet).text(
                (40, 60), notice.format(state), fill="black", font_size=52
            )
            sheet.save(image)
            files.extend([audio, image])
    return files


def pin(files):
    verify()
    revisions = {}
    for name in MODELS:
        entry = verify_artifacts(name)
        require(entry["status"] == "ok", "Provider")
        revisions[name] = entry["revision"]
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "helpers": {k: digest(HERE / k) for k in ("check.py", "olm_review.py")},
        "models": revisions,
        "policy": POLICY,
        "prompts": PROMPTS,
        "files": {f.name: digest(f) for f in files},
        "case_seconds": 720,
        "scope": "Generated diagnostic. Two themes per language, four polarity pairs each. Compare the modalities independently with the pair in both orders. Require conflict abstention on opposing sources. Critical requests must abstain. Audit PT, EN and CLI on first conflicting pair per theme. Different instruction and source languages can change speech detection.",
    }


def inspect(out):
    status = out["status"]
    err = (out.get("error") or {}).get("code")
    ex = out["execution"]
    require(
        not ex["generative_calls"] and ex["steps_used"] <= POLICY["max_steps"], "Budget"
    )
    if status == "ok":
        result = out["result"]
        require(out["result_evidence"] and out["evidence"], "Untraced answer")
        decision = result["relation"]
    else:
        require(not out.get("result"), "Partial decision")
        decision = err or status
    trace = out.get("evidence", [])
    joint = [e for e in trace if e["capability"] in ("rerank", "verify_claim")]
    kinds = [e["capability"] for e in trace]
    linked = False
    if "ocr" in kinds and "transcribe" in kinds and joint:
        linked = all(
            e["source"] is None and e["location"].get("sources") == [0, 1]
            for e in joint
        )
        require(
            linked and kinds.count("transcribe") == kinds.count("ocr") == 1,
            "Source attribution",
        )
    return {
        "status": status,
        "decision": decision,
        "linked": linked,
        "steps": ex["steps_used"],
        "peak_kib": ex.get("peak_tree_rss_kib"),
        "loads": ex["models_loaded"],
    }


async def case(session, files, i, a, b):
    lang, speech, _, yes, _ = FIXTURES[i]
    tokens = [
        grant(files[4 * i + 2 * a], ttl=900)["file_ref"],
        grant(files[4 * i + 2 * b + 1], ttl=900)["file_ref"],
    ]
    start = time.monotonic()
    rows = {}
    audits = {}
    try:
        for mode, refs in (
            ("speech", tokens[:1]),
            ("notice", tokens[1:]),
            ("both", tokens),
            ("reverse", tokens[::-1]),
        ):
            claim = speech.format(yes)
            inputs = {
                "claim": claim,
                "query": claim,
                "ocr_language": lang,
                "evidence_mode": "contrast" if len(refs) == 2 else "adaptive",
            }
            req = {
                "capabilities": ["verify_claim"],
                "file_refs": refs,
                "inputs": inputs,
                "language": lang,
                "policy": POLICY,
            }
            plan = await call(session, "preview", {"request": req})
            require(
                plan["status"] == "preview" and not plan["execution"]["steps"], "Plan"
            )
            tick = time.monotonic()
            rows[mode] = inspect(await call(session, "analyze", {"request": req}))
            rows[mode]["seconds"] = time.monotonic() - tick
            if mode == "both":
                critical = await call(
                    session,
                    "analyze",
                    {"request": {**req, "policy": {**POLICY, "risk": "critical"}}},
                )
                require(
                    critical["status"] == "abstain"
                    and not critical.get("result")
                    and not critical["execution"]["steps_used"],
                    "Unverified critical",
                )
                if (a, b) == (0, 1):
                    for key, prompt in PROMPTS.items():
                        out = await call(
                            session,
                            "ask",
                            {
                                "instruction": prompt,
                                "file_refs": refs,
                                "inputs": inputs,
                                "policy": POLICY,
                                "presentation": "diagnostic",
                            },
                        )
                        audits[key] = inspect(out)
                    audits["cli"] = inspect(await asyncio.to_thread(cli, req))
        elapsed = time.monotonic() - start
        require(elapsed < 720, "Deadline")
        return {
            "language": lang,
            "speech_negative": a,
            "notice_negative": b,
            "methods": rows,
            "audits": audits,
            "critical_abstained": True,
            "elapsed": elapsed,
        }
    finally:
        for t in tokens:
            revoke(t)


async def run():
    DEST.mkdir()
    files = fixtures()
    receipt = pin(files)
    (DEST / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    rows = []
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require(
            {"ocr", "transcribe", "rerank", "verify_claim"} <= caps["contracts"].keys(),
            "Discovery",
        )
        for i in range(len(FIXTURES)):
            for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
                row = await case(session, files, i, a, b)
                with (DEST / f"case-{len(rows)}.json").open("x") as f:
                    json.dump(row, f, allow_nan=False)
                rows.append(row)
    require(receipt == pin(files), "Drift")
    return {"receipt": receipt, "cases": rows}


if __name__ == "__main__":
    models = root() / "models"
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td),
    ):
        local = Path(td) / "models"
        local.mkdir()
        for name in MODELS:
            (local / name).symlink_to((models / name).resolve(strict=True))
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
