"""Check for silent omissions in real spreadsheet and presentation extraction."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server
from disconnected_trial import network
from extraction_cutoff import DATA, POLICY, WORD

import model_pool_mcp
from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

FOLDER = DATA / "office"
LIMIT = 600
KINDS = ("xlsx", "pptx")


def prepare():
    from openpyxl import Workbook
    from pptx import Presentation
    from pptx.util import Inches, Pt

    FOLDER.mkdir()
    for key, n in (("short", 2), ("long", 24)):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Observation", "Comment"])
        slides = Presentation()
        for i in range(n):
            entries = []
            for j in range(32):
                marker = WORD if (i, j) in ((0, 0), (n - 1, 31)) else "ordinary"
                line = f"{marker} {(i * 32 + j):04} " + ("reported quantity " * 8)
                sheet.append([str(i * 32 + j), line])
                entries.append(line)
            slide = slides.slides.add_slide(slides.slide_layouts[6])
            box = slide.shapes.add_textbox(
                Inches(0.25), Inches(0.3), Inches(9.5), Inches(6.9)
            )
            box.text = "\n".join(entries)
            for paragraph in box.text_frame.paragraphs:
                paragraph.font.size = Pt(6)
        slides.save(str(FOLDER / f"{key}.pptx"))
        workbook.save(FOLDER / f"{key}.xlsx")


def inventory(path):
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True)
        try:
            texts = [
                s
                for row in book.active.iter_rows(values_only=True)
                for s in row
                if isinstance(s, str)
            ]
        finally:
            book.close()
    else:
        from pptx import Presentation

        texts = [
            shape.text
            for slide in Presentation(str(path)).slides
            for shape in slide.shapes
            if shape.has_text_frame
        ]
    require(sum(s.count(WORD) for s in texts) == 2, "Reference count")
    return {
        "document": digest(path),
        "reference": 2,
        "characters": sum(map(len, texts)),
    }


async def run(kind, revision):
    start = time.monotonic()
    require(kind in KINDS and revision in ("baseline", "fixed"), "Unknown test")
    wheel = "alerts" if revision == "baseline" else "bulletin"
    receipt = HERE / f"results/delivery-{wheel}.json"
    expected = json.loads(receipt.read_text())["package"]
    package = Path(model_pool_mcp.__file__).parent
    require(
        all(digest(package / k) == v for k, v in expected.items()), "Unexpected engine"
    )
    engine = fingerprint()
    require(
        engine
        == json.loads((HERE / f"results/cut-{revision}.json").read_text())["engine"],
        "Environment drift",
    )
    out = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helper": digest(HERE / "extraction_cutoff.py"),
        "receipt": digest(receipt),
        "engine": engine,
        "net": network(),
        "policy": POLICY,
        "limit": LIMIT,
        "cases": {},
    }
    store = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        async with server() as (session, _):
            for size in ("short", "long"):
                path = FOLDER / f"{size}.{kind}"
                record = inventory(path)
                token = grant(path, ttl=LIMIT)["file_ref"]
                try:
                    for mode in ("layout", "literal", "pt", "en"):
                        t = time.monotonic()
                        args = {"file_ref": token, "policy": POLICY}
                        if mode in ("pt", "en"):
                            prompt = (
                                "Find" if mode == "en" else "Procura"
                            ) + f' "{WORD}"'
                            reply = await call(
                                session,
                                "ask",
                                {
                                    **args,
                                    "instruction": prompt,
                                    "presentation": "diagnostic",
                                },
                            )
                        else:
                            cap = "analyze_document" if mode == "layout" else "literal"
                            req = {
                                **args,
                                "capabilities": [cap],
                                "inputs": {"query": WORD} if mode == "literal" else {},
                            }
                            reply = await call(session, "analyze", {"request": req})
                        result = reply.get("result") or {}
                        require(
                            not reply["execution"]["generative_calls"]
                            and token not in json.dumps(reply),
                            "Trace",
                        )
                        record[mode] = {
                            "status": reply["status"],
                            "error": (reply.get("error") or {}).get("code"),
                            "count": result.get("count"),
                            "truncated": result.get("truncated"),
                            "traced": bool(
                                reply.get("result_evidence")
                                or reply.get("failure_trace")
                            ),
                            "seconds": time.monotonic() - t,
                        }
                        print(
                            kind,
                            size,
                            mode,
                            reply["status"],
                            record[mode]["error"],
                            result.get("count"),
                            file=sys.stderr,
                            flush=True,
                        )
                        require(time.monotonic() - start < LIMIT, "Case limit")
                finally:
                    revoke(token)
                out["cases"][size] = record
    out["seconds"] = time.monotonic() - start
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    else:
        print(json.dumps(asyncio.run(run(*sys.argv[1:])), indent=2))
