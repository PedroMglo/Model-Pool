"""Bilingual ask on a fixed sample of the already evaluated D01 population."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from olm_inventory import INDEX, RAW
from wheel_inventory import peak

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1"
ROOT = BASE / "docask"
PLAN = HERE / "page-pair-plan.json"
WHEEL = BASE / "rebuilt-metertext/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "b7b069d20c469af77af796472466e31125ec8de0fd00f30d9a8d2c759dc1fa81"
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 6144, "max_steps": 4}
CASE = 120
PROMPTS = {
    "ocr": {"pt": "Extrai por OCR o texto visível.", "en": "Run OCR on this image."},
    "analyze_document": {
        "pt": "Analisa o layout deste PDF.",
        "en": "Analyze the layout of this PDF.",
    },
}
GOALS = {"ocr": "ocr", "analyze_document": "layout"}


def environment(wheel, sha):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "header-audit", "Consumer")
    pins = {}
    for model in ("tesseract-fast", "docling-tableformer", "docling-heron"):
        record = verify_artifacts(model)
        require(record["status"] == "ok", "Weights")
        pins[model] = record["revision"]
    return {
        "protocol": LOCK,
        "worker_wheel": sha,
        "installed_files": check_install(wheel, sha),
        "engine": fingerprint(),
        "network": network(),
        "models": pins,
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


def pin():
    index = json.loads(INDEX.read_text())
    return {
        **environment(WHEEL, SHA),
        "dataset": digest(INDEX),
        "sample": {k: min(v["pdf_sha256"]) for k, v in index["groups"].items()},
        "prompts": PROMPTS,
        "policy": POLICY,
        "case_seconds": CASE,
        "score": digest(HERE / "page_pair_score.py"),
        "official": digest(HERE / "olm_score.py"),
        "design": "One lowest SHA256 PDF per D01 group. First page PNG via PDFium using D01 scale for OCR. English input language held fixed for both instruction languages. Alternate language order by group. Preview and actual ask, fresh per-request file grants. Evaluate upstream properties including baseline after sealing all predictions. Missing pages fail every check. No promotion or independent transfer claim.",
    }


async def query(client, prompt, path, inputs, policy, limit):
    start = time.monotonic()
    token = grant(path, ttl=limit + 30)["file_ref"] if path else None
    try:
        args = {
            "instruction": prompt,
            "inputs": inputs,
            "policy": policy,
            "presentation": "diagnostic",
        }
        if token:
            args["file_ref"] = token
        p = await client.tool("ask", **args, preview=True)
        before = time.monotonic()
        out = await client.tool("ask", **args)
        end = time.monotonic()
        require(not token or token not in json.dumps([p, out]), "Grant exposed")
    finally:
        if token:
            revoke(token)
    ex = out["execution"]
    memory = max(peak(client), ex.get("peak_tree_rss_kib") or 0)
    require(
        not p["execution"]["steps"]
        and not p["execution"]["models_loaded"]
        and not p["execution"]["generative_calls"]
        and not ex["generative_calls"]
        and ex["steps_used"] <= policy["max_steps"]
        and 0 < end - before < policy["max_seconds"]
        and time.monotonic() - start < limit
        and 0 < memory <= policy["max_mib"] * 1024,
        "Resource limits",
    )
    return {
        "wall": end - before,
        "case": time.monotonic() - start,
        "peak": memory,
        "preview": p,
        "out": out,
    }


def trace(row, lang, goal, steps):
    p, out = row["preview"], row["out"]
    ok = out["status"] in ("ok", "partial")
    selected = p["status"] == "preview" and all(
        r.get("plan", {}).get("steps") == [goal] for r in (p, out)
    )
    language = all(r.get("plan", {}).get("language") == lang for r in (p, out))
    ex = out["execution"]
    chain = out.get("evidence", [])
    ids = [e["id"] for e in chain]
    require(
        ex["steps"] == steps[: len(ex["steps"])]
        and (
            not ok
            or (
                ex["steps"] == steps
                and chain
                and out["answer"].strip()
                and out.get("result")
                and len(set(ids)) == len(ids)
                and out["result_evidence"][goal] == ids
                and all(e["provenance"]["engine"] for e in chain)
            )
        ),
        "Forbidden step or incomplete trace",
    )
    return {
        "selected": selected,
        "language": language,
        "status": out["status"],
        "trace": seal(chain) if chain else None,
        "wall": row["wall"],
        "case": row["case"],
        "peak": row["peak"],
        "loads": ex["models_loaded"],
    }


async def run(plan):
    import pypdfium2 as pdf

    require(plan == json.loads(PLAN.read_text()), "Changed plan")
    wanted = set(plan["sample"].values())
    paths = {
        sha: p for p in (RAW / "pdfs").rglob("*.pdf") if (sha := digest(p)) in wanted
    }
    require(len(paths) == len(wanted) == 7, "Sample")
    events = ROOT / "page.events"
    require(not events.exists(), "Existing run")
    files = {}
    with observe(events), patch.dict(os.environ, {"TOKENIZERS_PARALLELISM": "false"}):
        async with connect({}, [str(HERE.parent), "private_header_marker"]) as client:
            for i, (category, sha) in enumerate(plan["sample"].items()):
                original = paths[sha]
                raster = ROOT / (category + ".png")
                with pdf.PdfDocument(original) as doc:
                    require(len(doc) == 1, "Multiple pages")
                    page = doc[0]
                    page.render(
                        scale=min(3, 2400 / max(page.get_size()))
                    ).to_pil().save(raster)
                for lang in ("en", "pt") if i % 2 else ("pt", "en"):
                    for cap, path in (("ocr", raster), ("analyze_document", original)):
                        label = f"{category}-{lang}-{cap}"
                        async with asyncio.timeout(CASE):
                            row = await query(
                                client,
                                PROMPTS[cap][lang],
                                path,
                                {"ocr_language": "en"},
                                POLICY,
                                CASE,
                            )
                        output = ROOT / (label + ".json")
                        save(output, {"input": digest(path), "pdf": sha, **row})
                        files[label] = digest(output)
                        print(label, flush=True)
    counts = Counter(events.read_text().splitlines())
    require(
        set(counts) == {"started", "worker", "server"}
        and counts["server"] == 1
        and counts["started"] == 1 + counts["worker"],
        "Observer",
    )
    require(plan == pin(), "Drift")
    save(
        ROOT / "page-commit.json",
        {"plan": digest(PLAN), "events": dict(counts), "files": files},
    )


def prepare(plan):
    lock = json.loads((ROOT / "page-commit.json").read_text())
    require(
        plan == json.loads(PLAN.read_text()) and lock["plan"] == digest(PLAN), "Plan"
    )
    rows = {}
    for group, sha in plan["sample"].items():
        for cap in PROMPTS:
            for lang in ("pt", "en"):
                key = f"{group}-{lang}-{cap}"
                file = ROOT / (key + ".json")
                require(digest(file) == lock["files"][key], "Seal")
                row = json.loads(file.read_text())
                require(
                    row["pdf"] == sha
                    and row["input"]
                    == (
                        sha
                        if cap == "analyze_document"
                        else digest(ROOT / (group + ".png"))
                    ),
                    "Source",
                )
                stats = trace(row, lang, GOALS[cap], [cap])
                r = row["out"].get("result") or {}
                text = (
                    r.get("markdown", "")
                    if cap == "analyze_document"
                    else (r.get("pages") or [{}])[0].get("text", "")
                )
                require(
                    bool(text.strip()) == (stats["status"] in ("ok", "partial")),
                    "Empty success",
                )
                rows[key] = {
                    **stats,
                    "present": bool(text.strip()),
                    "text": seal(text),
                    "truncated": bool(r.get("truncated")),
                }
    save(ROOT / "prepared.json", {"lock": lock, "rows": rows})


if __name__ == "__main__":
    plan = pin()
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan)
    elif sys.argv[1:] == ["prepare"]:
        prepare(plan)
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run(plan))
