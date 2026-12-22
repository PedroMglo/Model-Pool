"""Exercise an office search where a second match lies beyond the output cap."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import LOCK, call, digest, require, server
from disconnected_trial import network

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

DATA = Path(__file__).resolve().parents[1] / "artifacts/benchmarks/v1/eia"
POLICY = {"max_seconds": 90, "max_threads": 1, "max_steps": 3, "max_mib": 8192}
WORD = "HORIZONELIMIT"


def prepare():
    from docx import Document

    for size, n in (("short", 2), ("long", 200)):
        path = DATA / f"{size}.docx"
        require(not path.exists(), "Retain the original fixture")
        d = Document()
        d.add_paragraph(WORD + " at the start")
        for i in range(n):
            d.add_paragraph(f"Observation {i} " + ("reported quantity " * 36))
        d.add_paragraph(WORD + " at the end")
        d.save(str(path))


async def run():
    from docx import Document

    store = root()
    out = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "net": network(),
        "policy": POLICY,
        "cases": {},
    }
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        async with server() as (session, _):
            for size in ("short", "long"):
                path = DATA / f"{size}.docx"
                paragraphs = Document(str(path)).paragraphs
                reference = sum(p.text.count(WORD) for p in paragraphs)
                require(reference == 2, "Reference")
                record = {
                    "document": digest(path),
                    "characters": sum(len(p.text) for p in paragraphs),
                    "reference": reference,
                }
                token = grant(path, ttl=600)["file_ref"]
                try:
                    for kind in ("literal", "en", "pt", "layout"):
                        if kind in ("literal", "layout"):
                            req = {
                                "capabilities": [
                                    "literal"
                                    if kind == "literal"
                                    else "analyze_document"
                                ],
                                "inputs": {"query": WORD} if kind == "literal" else {},
                                "policy": POLICY,
                                "file_ref": token,
                            }
                            reply = await call(session, "analyze", {"request": req})
                        else:
                            q = ("Find" if kind == "en" else "Procura") + f' "{WORD}"'
                            reply = await call(
                                session,
                                "ask",
                                {
                                    "instruction": q,
                                    "presentation": "diagnostic",
                                    "policy": POLICY,
                                    "file_ref": token,
                                },
                            )
                        body = reply.get("result") or {}
                        require(
                            not reply["execution"]["generative_calls"]
                            and token not in json.dumps(reply),
                            "Trace",
                        )
                        record[kind] = {
                            "status": reply["status"],
                            "count": body.get("count"),
                            "truncated": body.get("truncated"),
                            "issues": [
                                e["code"]
                                for e in reply.get("errors", reply.get("issues", []))
                            ],
                            "error": (reply.get("error") or {}).get("code"),
                            "charged": reply.get("failure_trace", {}).get(
                                "charged_steps"
                            ),
                            "steps": reply["execution"]["steps"],
                            "traced": bool(
                                reply.get("result_evidence")
                                or reply.get("failure_trace")
                            ),
                        }
                        print(
                            size,
                            kind,
                            reply["status"],
                            body.get("count"),
                            file=sys.stderr,
                            flush=True,
                        )
                finally:
                    revoke(token)
                out["cases"][size] = record
    return out


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
