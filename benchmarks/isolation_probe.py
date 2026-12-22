"""Two local MCP processes, private grants and a cancellation over JSON-RPC."""

import asyncio
import json
import os
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from statistics import median
from unittest.mock import patch

import psutil
from check import digest, require

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

VERSION = "2025-11-25"
ROUNDS = 64


class Client:
    def __init__(self, process, private):
        self.process = process
        self.private = private
        self.seq = 0

    async def send(self, method, params, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            self.seq += 1
            msg["id"] = self.seq
        self.process.stdin.write((json.dumps(msg) + "\n").encode())
        await self.process.stdin.drain()

    async def receive(self):
        while True:
            data = await asyncio.wait_for(self.process.stdout.readline(), timeout=60)
            require(
                data and all(s.encode() not in data for s in self.private),
                "Missing response or disclosed private marker",
            )
            row = json.loads(data)
            if "id" in row:
                require(row["id"] == self.seq, "Late or mismatched response")
                return row

    async def tool(self, name, **args):
        await self.send("tools/call", {"name": name, "arguments": args})
        result = (await self.receive())["result"]
        require(not result["isError"], "Transport error")
        return result["structuredContent"]


@asynccontextmanager
async def connect(settings, private):
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "model_pool_mcp.server",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=4 * 1024**2,
        env={**os.environ, **settings},
    )
    session = Client(process, private)
    try:
        await session.send(
            "initialize",
            {
                "protocolVersion": VERSION,
                "capabilities": {},
                "clientInfo": {"name": "offline-check", "version": "1"},
            },
        )
        require(
            (await session.receive())["result"]["protocolVersion"] == VERSION,
            "Protocol",
        )
        await session.send("notifications/initialized", {}, True)
        info = await session.tool("capabilities")
        require(info["storage_path"] is None, "Storage exposed")
        yield session
    finally:
        process.stdin.close()
        await asyncio.wait_for(process.wait(), timeout=60)


def request(token):
    return {"file_ref": token, "capabilities": ["count"], "inputs": {}}


async def exercise(s, own, other, words):
    costs = []
    busy = 0
    for _ in range(ROUNDS):
        before = time.monotonic()
        out = await s.tool("analyze", request=request(own))
        costs.append((time.monotonic() - before) * 1000)
        if out["status"] == "ok":
            require(
                out["result"]["words"] == words
                and out["result_evidence"]
                and not out["execution"]["models_loaded"],
                "Count",
            )
        else:
            require(
                out["error"]["code"] == "busy"
                and not out["failure_trace"]["charged_steps"],
                "Admission",
            )
            busy += 1
        denied = await s.tool("analyze", request=request(other))
        require(
            denied["error"]["code"] == "invalid_reference"
            and not denied["failure_trace"]["charged_steps"],
            "Foreign grant",
        )
    require(busy < ROUNDS, "Starvation")
    return {
        "rounds": ROUNDS,
        "cross_denied": ROUNDS,
        "busy": busy,
        "ok": ROUNDS - busy,
        "p50_ms": median(costs),
        "p95_ms": sorted(costs)[60],
    }


async def cancel(session, peer, token):
    inputs = {"texts": ["copper kettle " * 430] * 16, "embedding_role": "passage"}
    job = {
        "capabilities": ["embed"],
        "inputs": inputs,
        "policy": {"max_threads": 1, "max_mib": 2048, "max_seconds": 60},
    }
    plan = await session.tool("preview", request=job)
    require(plan["status"] == "preview", "Plan")
    await session.send("tools/call", {"name": "analyze", "arguments": {"request": job}})
    process = psutil.Process(session.process.pid)
    start = time.monotonic()
    rss = 0
    while time.monotonic() - start < 30:
        children = process.children()
        if children:
            worker = children[0]
            rss = worker.memory_info().rss
            if rss >= 80 * 1024**2:
                break
        await asyncio.sleep(0.02)
    else:
        raise ValueError("Worker startup")
    busy = await peer.tool("analyze", request=request(token))
    require(busy.get("error", {}).get("code") == "busy", "Contention")
    before = time.monotonic()
    await session.send(
        "notifications/cancelled",
        {"requestId": session.seq, "reason": "local cancellation test"},
        True,
    )
    result = await session.receive()
    require("error" in result and "result" not in result, "Cancellation")
    while worker.is_running() and time.monotonic() - before < 10:
        await asyncio.sleep(0.02)
    elapsed = time.monotonic() - before
    require(not worker.is_running(), "Orphan")
    for _ in range(100):
        out = await peer.tool("analyze", request=request(token))
        if out["status"] == "ok":
            break
        require(out["error"]["code"] == "busy", "Recovery")
        await asyncio.sleep(0.02)
    require(out["status"] == "ok" and out["result"]["words"] == 3, "Slot release")
    return {
        "worker_rss_kib": rss // 1024,
        "until_exit_ms": elapsed * 1000,
        "protocol_error": result["error"]["code"],
        "slot_recovered": True,
    }


async def run():
    model = (root() / "models/e5-small").resolve(strict=True)
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
    ):
        folder = Path(td)
        (folder / "models").mkdir()
        (folder / "models/e5-small").symlink_to(model)
        policies = [
            {"MODEL_POOL_CONSUMER": name, "MODEL_POOL_EXCLUDE": exclude}
            for name, exclude in [("catalogue", "stats"), ("notes", "embed")]
        ]
        tokens = []
        versions = []
        for i, settings in enumerate(policies):
            with patch.dict(os.environ, **settings):
                file = folder / f"input{i}.txt"
                file.write_text(
                    ["session-left secret", "session-right private note"][i]
                )
                tokens.append(grant(file, ttl=600)["file_ref"])
                versions.append(fingerprint())
        private = [td, *tokens, "session-left", "session-right"]
        async with (
            connect(policies[0], private) as a,
            connect(policies[1], private) as b,
        ):
            for session, cap, inputs in [
                (a, "stats", {"values": [1, 2]}),
                (b, "embed", {"texts": ["red"], "embedding_role": "query"}),
            ]:
                out = await session.tool(
                    "analyze", request={"capabilities": [cap], "inputs": inputs}
                )
                require(
                    out["status"] != "ok" and not out["failure_trace"]["charged_steps"],
                    "Policy",
                )
            trials = await asyncio.gather(
                exercise(a, *tokens, 2), exercise(b, *reversed(tokens), 3)
            )
            stopped = await cancel(a, b, tokens[1])
            for s, settings, t in zip((a, b), policies, tokens, strict=True):
                with patch.dict(os.environ, **settings):
                    revoke(t)
                out = await s.tool("analyze", request=request(t))
                require(out["error"]["code"] == "invalid_reference", "Revocation")
        return {
            "adapter": digest(Path(__file__)),
            "engines": versions,
            "protocol": VERSION,
            "rounds": trials,
            "cancel": stopped,
            "revoked": 2,
            "policy_denials": 2,
            "marker_disclosures": 0,
            "scope": "Trusted local launchers. Observed MCP replies and one cancellation while the E5 worker was resident. No remote identity or hard quota claim.",
        }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
