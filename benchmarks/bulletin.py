"""Recover a public statistical bulletin via two separate MCP readings."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

DATA = HERE.parent / "artifacts/benchmarks/v1/eia"
PDF = DATA / "sec7.pdf"
PLAN = HERE / "bulletin-plan.json"
DEST = DATA / "sealed"
POLICY = {"max_seconds": 60, "max_mib": 2048, "max_threads": 1, "max_steps": 2}
YEARS = list(range(2010, 2024))
COLUMNS = {
    "01": 11,
    **{f"0{i}{s}": (13 if i == 2 else 11) for i in range(2, 5) for s in "ABC"},
    "05": 6,
    "06": 8,
    **{f"0{i}{s}": (15 if i == 7 else 14) for i in (7, 8) for s in "abcd"},
}
N = 64
LIMIT = 1200


def plan():
    import pypdfium2 as pdf
    from PIL import __version__ as pillow

    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "bulletin", "Consumer")
    ocr = verify_artifacts("tesseract-fast")
    require(ocr["status"] == "ok", "Missing OCR")
    return {
        "protocol": LOCK,
        "credit": "U.S. Energy Information Administration (November 24, 2026). Monthly Energy Review. Electricity.",
        "reuse": "https://www.eia.gov/about/copyrights_reuse.php",
        "index": "https://www.eia.gov/totalenergy/data/monthly/",
        "document": "https://www.eia.gov/totalenergy/data/monthly/pdf/sec7.pdf",
        "csv": "https://www.eia.gov/totalenergy/data/browser/csv.php?tbl=T07.{key}",
        "files": {
            f.name: digest(f)
            for f in [PDF, DATA / "index.html", *(DATA / f"{k}.csv" for k in COLUMNS)]
        },
        "columns": COLUMNS,
        "years": YEARS,
        "pages": N,
        "engine": fingerprint(),
        "isolation": network(),
        "policy": POLICY,
        "case_seconds": LIMIT,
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
        "ocr": ocr["revision"],
        "binary": digest(Path(shutil.which("tesseract"))),
        "raster": [str(pdf.PYPDFIUM_INFO), str(pdf.PDFIUM_INFO), pillow, 3],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "bulletin.py",
                "bulletin_score.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "olm_review.py",
            )
        },
        "scope": "Supplement. One document, columns supplied from CSV metadata. Table 7.1 development. Others evaluation, annual YYYY13, 2010-23, all ordered columns. Not independent replications. No exposure of CSV values to MCP.",
        "budget": "One document including rendering, model startup, inspection, selection and scoring. One request per mode and page in blocks <=30. No retries. First and last pages for CLI/parity. PT/EN ask for page reading. Blocked OCR as negative control.",
        "methods": "Native PDF text with OCR prohibited vs raster-only OCR at 3x. Evaluator locates table and year by text patterns. Strict row length, no positional hints. Compare independent modes, agreement and union refusing conflicts. Exact decimal comparison at displayed precision, half unit tolerance for rounded values. Count missing, unsupported and non-numeric references separately. Report accepted precision, coverage, errors recovered, introduced and shared.",
    }


async def request(client, path, mode, n, parity):
    cap = {"native": "read_page", "raster": "ocr", "count": "count_pages"}[mode]
    token = grant(path)["file_ref"]
    settings = POLICY if mode == "raster" else {**POLICY, "exclude": ["ocr"]}
    inputs = {} if mode == "raster" else {"page": n}
    req = {
        "capabilities": [cap],
        "file_ref": token,
        "language": "en",
        "policy": settings,
        "inputs": inputs,
    }
    try:
        preview = await client.tool("preview", request=req)
        require(
            preview["status"] == "preview" and not preview["execution"]["steps"],
            f"Preview {mode} {preview['status']}",
        )
        start = time.monotonic()
        out = await client.tool("analyze", request=req)
        duration = time.monotonic() - start
        result = out.get("result") or {}
        text = result.get("text", "")
        if mode == "raster" and result.get("pages"):
            (image,) = result["pages"]
            require(image["page"] == 1, "Image page")
            text = image["text"]
        ex = out["execution"]
        require(
            not ex["generative_calls"] and token not in json.dumps(out),
            "Generation or disclosure",
        )
        if mode != "raster":
            require(ex["models_loaded"] == 0, "Model on native path")
        if out["status"] == "ok":
            require(
                ex["steps"] == [cap]
                and out.get("result_evidence")
                and ex["peak_tree_rss_kib"] <= 2048 * 1024,
                "Missing trace or memory limit",
            )
            if mode == "count":
                require(result["pages"] == N, "Unexpected page count")
            else:
                require(
                    text.strip() and len(text) < 100000 and not result.get("truncated"),
                    "Lost text",
                )
            if mode == "native":
                require(
                    result["method"] == "pdfium_text"
                    and result["page"] == n
                    and result["pages"] == N,
                    "Page identity",
                )
        checks = {}
        if parity:
            other = await asyncio.to_thread(cli, req)
            checks["cli"] = other["status"] == out["status"] and other.get(
                "result"
            ) == out.get("result")
            if mode == "native":
                for lang, q in (("pt", f"Lê a página {n}"), ("en", f"Read page {n}")):
                    other = await client.tool(
                        "ask", instruction=q, file_ref=token, policy=settings
                    )
                    pages = (other.get("result") or {}).get("pages") or []
                    checks[lang] = bool(
                        pages and pages[0]["text"] == result.get("text")
                    )
            if mode == "raster":
                denied = await client.tool(
                    "analyze",
                    request={**req, "policy": {**settings, "exclude": ["ocr"]}},
                )
                checks["prohibited"] = bool(
                    denied["status"] != "ok"
                    and not denied.get("result")
                    and not denied["execution"]["steps"]
                )
        return {
            "text": text,
            "seconds": duration,
            "status": out["status"],
            "error": (out.get("error") or {}).get("code"),
            "checks": checks,
            "models": ex["models_loaded"],
            "peak_kib": ex["peak_tree_rss_kib"],
            "traced": bool(out.get("result_evidence")),
        }
    finally:
        revoke(token)


async def run(probe=False):
    import pypdfium2 as pdf

    started = time.monotonic()
    network()
    store = root()
    if not probe:
        require(plan() == json.loads(PLAN.read_text()), "Drift")
        DEST.mkdir()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
        pdf.PdfDocument(PDF) as doc,
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        async with connect({}, [str(DATA), home]) as client:
            count = await request(client, PDF, "count", 1, False)
            require(count["status"] == "ok", "Count failed")
            files = {}
            for block in [3] if probe else range(1, N + 1, 30):
                for n in range(block, block + 1 if probe else min(block + 30, N + 1)):
                    parity = probe or n in (1, N)
                    t = time.monotonic()
                    native = await request(client, PDF, "native", n, parity)
                    begin = time.monotonic()
                    png = Path(home) / f"page-{n}.png"
                    doc[n - 1].render(scale=3).to_pil().save(png, format="PNG")
                    render = time.monotonic() - begin
                    raster = await request(client, png, "raster", n, parity)
                    row = {
                        "page": n,
                        "native": native,
                        "raster": raster,
                        "render": render,
                        "image": digest(png),
                        "total": time.monotonic() - t,
                    }
                    if probe:
                        for k in ("native", "raster"):
                            print(k, {a: b for a, b in row[k].items() if a != "text"})
                            print(
                                row[k]["text"][:145],
                                [
                                    s[:110]
                                    for s in row[k]["text"].splitlines()
                                    if "2021" in s
                                ][:1],
                            )
                        return
                    f = DEST / f"{n}.json"
                    with f.open("x") as stream:
                        json.dump(row, stream, allow_nan=False)
                    files[f.name] = digest(f)
                    print(
                        n,
                        native["status"],
                        raster["status"],
                        round(row["total"], 2),
                        file=sys.stderr,
                        flush=True,
                    )
                    require(time.monotonic() - started < LIMIT, "Case limit")
    require(plan() == json.loads(PLAN.read_text()), "Drift")
    with (DEST / "seal").open("x") as stream:
        json.dump(
            {
                "plan": digest(PLAN),
                "files": files,
                "count": count,
                "seconds": time.monotonic() - started,
            },
            stream,
            allow_nan=False,
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        print(json.dumps(plan(), indent=2, allow_nan=False))
    elif sys.argv[1:] in (["probe"], ["run"]):
        asyncio.run(run(sys.argv[1] == "probe"))
    else:
        raise SystemExit("plan | probe | run")
