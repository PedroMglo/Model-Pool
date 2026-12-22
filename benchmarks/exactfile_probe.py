"""Cross-wheel replay of a plain text boundary without changing the daily evaluator."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install, cli, seal
from disconnected_trial import network

from model_pool_mcp.references import grant, revoke

DOC = HERE.parent / "artifacts/benchmarks/v1/meter/implementation-060.md"
SHA = "3539c06deb09b5ba39e4f321592748b6491e1e99d53cb185789d7ada63f51b06"


def validate(out, text, target, expected):
    ex = out["execution"]
    require(ex["models_loaded"] == ex["generative_calls"] == 0, "Inference")
    require(out["status"] == expected, "Unexpected status")
    if expected != "ok":
        require(not out.get("result"), "Unexpected result")
        return
    count, search = out["result"]["count"], out["result"]["literal"]
    require(
        (count["characters"], count["lines"], count["words"])
        == (len(text), len(text.splitlines()), len(text.split())),
        "Count",
    )
    require(
        search["count"] == text.count(target) == len(search["matches"]) > 0
        and not search["truncated"]
        and all(
            text.splitlines()[h["line"] - 1].startswith(target, h["column"] - 1)
            for h in search["matches"]
        ),
        "Search",
    )
    require(out.get("result_evidence") and out.get("evidence"), "Trace")


async def exercise(stage, wheel):
    verify()
    require(digest(DOC) == SHA, "Fixture")
    receipt = HERE / f"results/offline-{stage}.json"
    expected = json.loads(receipt.read_text())["installation"]["candidate"]["wheel"]
    count = check_install(wheel, expected)
    current = stage == "exactfile"
    rows = []
    text = DOC.read_text()
    headings = [x for x in text.splitlines() if x.startswith("## ") and '"' not in x][
        :5
    ]
    require(len(headings) == 5, "Headings")
    async with server() as (client, protocol):
        info = await call(client, "capabilities", {})
        for cap in ("count", "literal"):
            require(
                ("text_file_limit" in info["contracts"][cap]) == current, "Discovery"
            )
        ref = grant(DOC)["file_ref"]
        try:
            for heading in headings:
                prompt = f'For the migration notes, find the heading "{heading}" and count words in {DOC.name}. Skip embeddings.'
                out = await call(
                    client,
                    "ask",
                    {
                        "file_ref": ref,
                        "presentation": "diagnostic",
                        "instruction": prompt,
                    },
                )
                validate(out, text, heading, "ok" if current else "clarify")
                rows.append([seal(prompt), out["status"]])
        finally:
            revoke(ref)
        limits = []
        for n in (100000, 100001, 400000, 400001):
            f = Path(os.environ["XDG_RUNTIME_DIR"]) / "log.txt"
            fixture = "x" * (n - 6) + "\nPorto"
            f.write_bytes(fixture.encode())
            ref = grant(f)["file_ref"]
            try:
                req = {
                    "file_ref": ref,
                    "capabilities": ["count", "literal"],
                    "inputs": {"query": "Porto"},
                }
                out = await call(client, "analyze", {"request": req})
                good = n <= (400000 if current else 100000)
                validate(out, fixture, "Porto", "ok" if good else "error")
                if good:
                    other = cli("analyze", req)
                    validate(other, fixture, "Porto", "ok")
                    require(out["result"] == other["result"], "CLI mismatch")
                else:
                    require(out["error"]["code"] == "input_limit", "Error")
                limits.append([n, out["status"]])
            finally:
                revoke(ref)
    return {
        "protocol": LOCK,
        "stdio": protocol,
        "isolation": network(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("context_migration.py", "check.py", "disconnected_trial.py")
        },
        "installation": digest(receipt),
        "stage": stage,
        "wheel": expected,
        "files": count,
        "document": SHA,
        "bytes": DOC.stat().st_size,
        "characters": len(text),
        "asks": rows,
        "limits": limits,
        "scope": "Five failing daily prompts on unchanged bytes via MCP. Four synthetic byte boundaries via MCP, with CLI parity on accepted boundaries. Zero models and generation required. No independent quality claim.",
    }


if __name__ == "__main__":
    stage = sys.argv[1]
    require(stage in ("meter", "exactfile"), "Stage")
    network()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        print(json.dumps(asyncio.run(exercise(stage, Path(sys.argv[2]))), indent=2))
