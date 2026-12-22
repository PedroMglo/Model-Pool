"""Independent technical manual. Test gap propagation without assuming formula truth."""

import asyncio
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1/manual"
INPUTS = BASE / "inputs"
PLAN = HERE / "manual-plan.json"
SOURCE = "7b3c242882ff7da7c71e24ffcc0356a8eb2262d9090867d51959e109f2f819e9"
POLICY = {"max_seconds": 120, "max_mib": 6144, "max_steps": 4, "max_threads": 2}
PROMPTS = {
    "count_pages": ["Quantas páginas?", "How many pages?"],
    "analyze_document": ["Mostra o layout", "Show the layout"],
}


def freeze():
    verify()
    require(digest(INPUTS / "manual.pdf") == SOURCE, "Source")
    blocks = {}
    for start in range(1, 66, 13):
        path = INPUTS / f"block-{start}.pdf"
        info = subprocess.run(
            ["pdfinfo", path], capture_output=True, check=True, text=True
        )
        require(re.search(r"^Pages:\s+13$", info.stdout, re.MULTILINE), "Pages")
        blocks[path.name] = digest(path)
    models = {}
    for name in ("docling-heron", "docling-tableformer", "tesseract-fast"):
        info = verify_artifacts(name)
        require(info["status"] == "ok", "Weights")
        models[name] = info["revision"]
    return {
        "protocol": LOCK,
        "source": SOURCE,
        "license": "GFDL-1.1-or-later, page 2",
        "credit": "The Speex Codec Manual, Jean-Marc Valin, 1.2 Beta 3, 2007. Fedora speexdsp 1.2.1-10.fc44.",
        "blocks": blocks,
        "tools": {
            k: digest(Path("/usr/bin") / k)
            for k in ("pdfinfo", "pdfseparate", "pdfunite", "tesseract")
        },
        "helpers": {
            k: digest(HERE / k)
            for k in ("manual.py", "check.py", "disconnected_trial.py", "olm_review.py")
        },
        "engine": fingerprint(),
        "models": models,
        "policy": POLICY,
        "prompts": PROMPTS,
        "case_seconds": 1200,
        "scope": "Diagnostic only. Original 65 pages, consecutive blocks of 13 with Poppler. One group. Preview and analyze every block. PT, EN and CLI on every page count and blocks beginning at 1 and 27 for layout. English source. No truth for formula recognition. Test warning and evidence consistency. Store no text in published report.",
    }


def assess(cap, out):
    ex = out["execution"]
    status = out["status"]
    require(
        ex["generative_calls"] == 0
        and ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Resource",
    )
    row = {
        "status": status,
        "peak": ex["peak_tree_rss_kib"],
        "loads": ex["models_loaded"],
    }
    if status not in ("ok", "partial"):
        require(not out.get("result"), "Error result")
        return {**row, "error": out["error"]["code"]}
    result = out["result"]
    eid = out["evidence"][-1]
    require(
        eid["capability"] == cap
        and any(eid["id"] in ids for ids in out["result_evidence"].values()),
        "Evidence",
    )
    require(result["pages"] == 13, "Page count")
    row["pages"] = result["pages"]
    if cap == "count_pages":
        require(ex["models_loaded"] == 0 and status == "ok", "Deterministic")
    else:
        text = result["markdown"]
        require(text.strip(), "No text")
        markers = text.lower().count("<!-- formula-not-decoded -->")
        require(
            markers
            == result["undecoded_formula_markers"]
            == eid["location"].get("undecoded_formula_markers", 0)
            and (not markers or status == "partial")
            and any(x["code"] == "formula_not_decoded" for x in result["errors"])
            == bool(markers),
            "Gap propagation",
        )
        row.update(
            markers=markers,
            characters=len(text),
            truncated=result["truncated"],
            tables=result["tables"],
        )
    return row


async def run():
    network()
    pin = freeze()
    require(pin == json.loads(PLAN.read_text()), "Drift")
    work = BASE / "results"
    work.mkdir()
    async with server() as (client, _):
        caps = await call(client, "capabilities", {})
        require("formulas" in caps["contracts"]["analyze_document"], "Discovery")
        groups = {}
        for filename in pin["blocks"]:
            started = time.monotonic()
            ref = grant(INPUTS / filename, ttl=1200)["file_ref"]
            rows = {}
            try:
                for cap, prompts in PROMPTS.items():
                    inputs = {"ocr_language": "en"} if cap == "analyze_document" else {}
                    args = {"inputs": inputs, "file_ref": ref, "policy": POLICY}
                    req = {**args, "capabilities": [cap]}
                    preview = await call(client, "preview", {"request": req})
                    require(
                        preview["status"] == "preview"
                        and not preview["execution"]["steps"],
                        "Preview",
                    )
                    tick = time.monotonic()
                    out = await call(client, "analyze", {"request": req})
                    row = assess(cap, out)
                    row["seconds"] = time.monotonic() - tick
                    parity = []
                    if cap == "count_pages" or filename in (
                        "block-1.pdf",
                        "block-27.pdf",
                    ):
                        for q in prompts:
                            other = await call(
                                client,
                                "ask",
                                {
                                    **args,
                                    "instruction": q,
                                    "presentation": "diagnostic",
                                },
                            )
                            assess(cap, other)
                            parity.append(
                                out["status"] == other["status"]
                                and other.get("result") == out.get("result")
                            )
                        other = await asyncio.to_thread(cli, req)
                        assess(cap, other)
                        parity.append(
                            out["status"] == other["status"]
                            and other.get("result") == out.get("result")
                        )
                    rows[cap] = {**row, "parity": parity}
            finally:
                revoke(ref)
            rows["elapsed"] = time.monotonic() - started
            require(rows["elapsed"] < pin["case_seconds"], "Deadline")
            groups[filename] = rows
            (work / f"{filename}.json").write_text(json.dumps(rows, allow_nan=False))
    require(pin == freeze(), "Drift")
    network()
    return {"receipt": pin, "groups": groups}


if __name__ == "__main__":
    print(
        json.dumps(
            freeze() if sys.argv[1] == "plan" else asyncio.run(run()),
            indent=2,
            allow_nan=False,
        )
    )
