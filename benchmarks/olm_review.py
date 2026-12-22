"""D01. Predict without reading property payloads. Keep all page data private."""

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server
from olm_inventory import DATA, INDEX, RAW, inventory

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

PROMPTS = ["Lê a página 1", "Read page 1"]
JOBS = {"read_page": 4, "ocr": 4, "analyze_document": 2}
POLICY = {"max_seconds": 120, "max_threads": 1, "max_mib": 6144, "max_steps": 4}


def receipt(arm):
    require(inventory() == json.loads(INDEX.read_text()), "Inputs changed")
    pins = {}
    for model in ["tesseract-fast", "docling-tableformer", "docling-heron"]:
        pin = verify_artifacts(model)
        require(pin["status"] == "ok", "Model drift")
        pins[model] = pin["revision"]
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "pins": pins,
        "tesseract": digest(Path(shutil.which("tesseract"))),
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
        "arm": arm,
        "language": "en",
        "policy": POLICY,
        "jobs": JOBS[arm],
        "case_seconds": 1200,
        "arm_seconds": 390 if arm != "read_page" else 420,
        "parity": "first of every 100 in SHA256 order, read_page only, ask PT/EN with inferred language and CLI",
        "prompts": PROMPTS,
        "score": "upstream single test on unmodified output, mandatory baseline per PDF, missing output fails all properties. Native component retains only pdfium_text.",
        "ocr_input": "page one PNG, PDFium scale min(3,2400/long edge)",
    }


def cli(req):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        check=False,
        timeout=125,
    )
    return json.loads(p.stdout)


def compare(out, text):
    result = out.get("result") or {}
    pages = result.get("pages")
    got = pages[0]["text"] if isinstance(pages, list) and pages else result.get("text")
    return {
        "status": out["status"],
        "match": bool(text and text == got),
        "traced": bool(out.get("result_evidence")),
    }


async def predict(session, path, arm, check_parity, pin):
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        if arm == "ocr":
            import pypdfium2 as pdf

            with pdf.PdfDocument(path) as doc:
                page = doc[0]
                path = Path(tmp) / "page.png"
                page.render(scale=min(3, 2400 / max(page.get_size()))).to_pil().save(
                    path
                )
        token = grant(path, ttl=600)["file_ref"]
        try:
            base = {"file_ref": token, "inputs": {"page": 1}, "policy": POLICY}
            req = dict(**base, capabilities=[arm], language="en")
            plan = await call(session, "preview", {"request": req})
            require(not plan["execution"]["steps"], "preview ran inference")
            tick = time.monotonic()
            out = await call(session, "analyze", {"request": req})
            elapsed = time.monotonic() - tick
            result = out.get("result") or {}
            text = result.get("markdown" if arm == "analyze_document" else "text", "")
            if arm == "ocr" and result.get("pages"):
                require(len(result["pages"]) == 1, "Single raster")
                text = result["pages"][0]["text"]
            ex = out["execution"]
            require(not ex["generative_calls"], "generation")
            if out["status"] == "ok":
                require(text.strip() and out.get("result_evidence"), "invalid success")
            parity = {}
            if check_parity and arm == "read_page":
                for lang, instruction in zip(("pt", "en"), PROMPTS, strict=True):
                    other = await call(
                        session, "ask", dict(**base, instruction=instruction)
                    )
                    parity[lang] = compare(other, text)
                parity["cli"] = compare(await asyncio.to_thread(cli, req), text)
            seconds = time.monotonic() - start
            require(seconds < pin["arm_seconds"], "Case budget")
            return {
                "status": out["status"],
                "error": (out.get("error") or {}).get("code"),
                "preview": plan["status"],
                "method": result.get("method", arm),
                "text": text,
                "truncated": result.get("truncated", False),
                "traced": bool(out.get("result_evidence")),
                "seconds": seconds,
                "analyze": elapsed,
                "peak_kib": ex.get("peak_tree_rss_kib"),
                "models": ex["models_loaded"],
                "parity": parity,
            }
        finally:
            revoke(token)


async def shard(todo, folder, pin):
    store = root()
    arm = pin["arm"]
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        require(fingerprint() == pin["engine"], "Worker mismatch")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(arm in caps["contracts"], "capability")
            for i, (sha, path) in todo:
                data = await predict(session, path, arm, i % 100 == 0, pin)
                with (folder / f"{sha}.json").open("x") as stream:
                    json.dump(data, stream, sort_keys=True, allow_nan=False)


def worker(args):
    asyncio.run(shard(*args))


def run(arm):
    start = time.monotonic()
    pin = receipt(arm)
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix=arm + "-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    tasks = list(
        enumerate(sorted((digest(p), p) for p in (RAW / "pdfs").rglob("*.pdf")))
    )
    n = pin["jobs"]
    with ProcessPoolExecutor(max_workers=n) as pool:
        list(pool.map(worker, [(tasks[i::n], folder, pin) for i in range(n)]))
    require(receipt(arm) == pin, "receipt")
    manifest = {sha: digest(folder / f"{sha}.json") for _, (sha, _) in tasks}
    require(len(manifest) == 1403, "missing")
    (folder / "predictions.json").write_text(json.dumps(manifest, sort_keys=True))
    return {
        "receipt": pin,
        "sealed": digest(folder / "predictions.json"),
        "seconds": time.monotonic() - start,
        "folder": folder.name,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=JOBS)
    print(json.dumps(run(parser.parse_args().arm), indent=2))
