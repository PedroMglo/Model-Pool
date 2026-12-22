"""Local P01 compatibility. Request each negotiated revision on a fresh stdio pipe."""

import asyncio
import json
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import Client
from stdio_start import LIMIT, ROOT, close

VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
PROMPTS = {
    "pt": "Qual é a média destes valores?",
    "en": "What is the mean of these values?",
}
INPUTS = {"values": [1, 2, 3, 4, 5]}
VALID = {"capabilities": ["stats"], "inputs": INPUTS}
MARKER = "synthetic-p01-argument"


async def request(c, method, params):
    await c.send(method, params)
    reply = await c.receive()
    require(reply["jsonrpc"] == "2.0" and "error" not in reply, "RPC")
    return reply["result"]


async def call(c, name, args):
    raw = await request(c, "tools/call", {"name": name, "arguments": args})
    (text,) = raw["content"]
    require(
        not raw["isError"]
        and text["type"] == "text"
        and json.loads(text["text"]) == raw["structuredContent"],
        "Text and structured data",
    )
    return raw["structuredContent"]


def stats(out):
    execution = out["execution"]
    result = out["result"]
    (e,) = out["evidence"]
    (op,) = out["operations"]
    require(
        out["status"] == "ok"
        and execution["steps"] == ["stats"]
        and execution["steps_used"] == 1
        and execution["models_loaded"] == execution["generative_calls"] == 0
        and (result["sum"], result["count"], result["mean"], result["median"])
        == (15, 5, 3, 3)
        and out["result_evidence"] == {"stats": [e["id"]]}
        and e["id"] == op["evidence_id"]
        and e["capability"] == op["capability"] == "stats"
        and e["source"] == 0
        and not e["depends_on"],
        "Result or trace",
    )
    return result


async def scenarios(c, revision):
    init = await request(
        c,
        "initialize",
        {
            "protocolVersion": revision,
            "capabilities": {},
            "clientInfo": {"name": "offline-p01", "version": "1"},
        },
    )
    require(
        init["protocolVersion"] == revision and "tools" in init["capabilities"],
        "Negotiation",
    )
    await c.send("notifications/initialized", {}, True)
    listing = await request(c, "tools/list", {})
    tools = {t["name"]: t for t in listing["tools"]}
    require(
        len(tools) == len(listing["tools"])
        and not listing.get("nextCursor")
        and "capabilities" in tools,
        "Discovery",
    )
    for name in ("analyze", "preview", "ask"):
        require(
            tools[name]["inputSchema"]["required"]
            == ["instruction" if name == "ask" else "request"],
            "Tool schema",
        )
    info = await call(c, "capabilities", {})
    require(
        info["storage_path"] is None
        and info["schema_version"] == info["policy_version"] == 1
        and len(info["contracts"]) == 35
        and "stats" in info["contracts"],
        "Contracts",
    )
    plan = await call(c, "preview", {"request": VALID})
    usage = plan["execution"]
    require(
        plan["status"] == "preview"
        and not plan["result"]
        and not plan["evidence"]
        and not usage["steps"]
        and usage["models_loaded"]
        == usage["generative_calls"]
        == usage["steps_used"]
        == 0,
        "Preview",
    )
    expected = stats(await call(c, "analyze", {"request": VALID}))
    for invalid in (
        {**VALID, "schema_version": 999},
        {"inputs": {"file_type": MARKER}},
    ):
        out = await request(
            c, "tools/call", {"name": "analyze", "arguments": {"request": invalid}}
        )
        require(
            out["isError"]
            and not out.get("structuredContent")
            and "Invalid tool arguments" in out["content"][0]["text"]
            and "input_value" not in json.dumps(out),
            "Invalid input",
        )
    for language, instruction in PROMPTS.items():
        out = await call(
            c,
            "ask",
            {
                "instruction": instruction,
                "inputs": INPUTS,
                "presentation": "diagnostic",
            },
        )
        require(
            stats(out) == expected
            and out["plan"]["language"] == language
            and out["plan"]["steps"] == ["stats"],
            "Bilingual recovery",
        )
    return {
        "negotiated": init["protocolVersion"],
        "tools": len(tools),
        "contracts": len(info["contracts"]),
        "scenarios": ["initialize", "discovery", "valid", "invalid"],
        "rejected": 2,
        "traced": 3,
        "recovery": list(PROMPTS),
        "preview_steps": usage["steps_used"],
        "mean": expected["mean"],
    }


async def one(revision, folder):
    events = folder / "events"
    settings = {
        **os.environ,
        "MODEL_POOL_HOME": str(folder),
        "XDG_RUNTIME_DIR": str(folder),
        "PYTHONPATH": str(HERE / "observation"),
        "MODEL_POOL_CONSUMER": "p01",
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    with (folder / "log").open("xb") as err:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "model_pool_mcp.server",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=LIMIT,
            stderr=err,
            env=settings,
        )
        try:
            async with asyncio.timeout(15):
                result = await scenarios(
                    Client(proc, [MARKER, str(folder), str(HERE.parent)]), revision
                )
        finally:
            cleanup = await close(proc)
    require(
        cleanup == "exited"
        and proc.returncode == 0
        and MARKER.encode() not in (folder / "log").read_bytes()
        and events.read_text().splitlines() == ["started", "server"],
        "Events or disclosure",
    )
    return result


async def run():
    verify()
    isolation = network()
    record = json.loads((HERE / "results/offline-stdio-start.json").read_bytes())
    wheel = ROOT / "rebuilt-stdio-start/model_pool_mcp-0.5.1-py3-none-any.whl"
    count = check_install(wheel, record["installation"]["candidate"]["wheel"])
    trials = {}
    for revision in VERSIONS:
        with tempfile.TemporaryDirectory(dir=ROOT / "stdio-start") as folder:
            trials[revision] = await one(revision, Path(folder))
    return {
        "protocol": LOCK,
        "network": isolation,
        "python": sys.version.split()[0],
        "sdk": version("mcp"),
        "wheel": digest(wheel),
        "files": count,
        "helpers": {
            p: digest(HERE / p)
            for p in (
                "stdio_protocols.py",
                "stdio_start.py",
                "isolation_probe.py",
                "context_migration.py",
                "observation/sitecustomize.py",
                "check.py",
                "disconnected_trial.py",
            )
        },
        "versions": trials,
        "scope": "P01 local stdio smoke tests. One deterministic stats example per revision, reused in both languages. No official certification, HTTP or workload quality estimate.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
