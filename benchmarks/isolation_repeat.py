"""Repeated cancellation and mid-request revocation, with two trusted launchers."""

import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import psutil
from check import HERE, digest, require
from isolation_probe import VERSION, cancel, connect, exercise, request

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

CYCLES = 6
VISION = {"max_threads": 1, "max_mib": 2048, "max_seconds": 60}


async def image_trial(session, peer, settings, picture, secrets, peer_token, action):
    withdraw = action != "vision"
    ocr = action == "ocr_revocation"
    with patch.dict(os.environ, **settings):
        token = grant(picture, ttl=180)["file_ref"]
    secrets.append(token)
    job = {
        "file_ref": token,
        "inputs": {"ocr_language": "en"} if ocr else {},
        "policy": VISION,
        "capabilities": ["ocr" if ocr else "detect_objects"],
    }
    plan = await session.tool("preview", request=job)
    require(plan["status"] == "preview", "Plan")
    await session.send("tools/call", {"name": "analyze", "arguments": {"request": job}})
    process = psutil.Process(session.process.pid)
    start = time.monotonic()
    while time.monotonic() - start < 30:
        children = process.children()
        if children:
            worker = children[0]
            rss = worker.memory_info().rss
            if rss >= 48 * 1024**2:
                break
        await asyncio.sleep(0.01)
    else:
        raise ValueError("Vision worker startup")
    busy = await peer.tool("analyze", request=request(peer_token))
    require(busy.get("error", {}).get("code") == "busy", "Contention")
    require(worker.is_running(), "Worker ended before intervention")
    before = time.monotonic()
    if withdraw:
        with patch.dict(os.environ, **settings):
            revoke(token)
        response = await session.receive()
        out = response["result"]["structuredContent"]
        require(
            out["status"] == "error"
            and out["error"]["code"] == "invalid_reference"
            and out["failure_trace"]["phase"] == ("return" if ocr else "execution")
            and not out["failure_trace"]["worker_errors"]
            and out["failure_trace"]["worker_attempts"] == 1
            and not any(k in out for k in ("result", "evidence", "result_evidence")),
            f"Revoked output {sorted(out)}, {out.get('failure_trace')}, {out.get('status')}",
        )
    else:
        await session.send(
            "notifications/cancelled",
            {"requestId": session.seq, "reason": "diag"},
            True,
        )
        response = await session.receive()
        require("error" in response and "result" not in response, "Cancellation")
        with patch.dict(os.environ, **settings):
            revoke(token)
    while worker.is_running() and time.monotonic() - before < 10:
        await asyncio.sleep(0.02)
    elapsed = time.monotonic() - before
    require(not worker.is_running(), "Orphan")
    denied = await session.tool("analyze", request=job)
    require(denied["error"]["code"] == "invalid_reference", "Revoked grant")
    for _ in range(100):
        out = await peer.tool("analyze", request=request(peer_token))
        if out["status"] == "ok":
            break
        require(out["error"]["code"] == "busy", "Recovery")
        await asyncio.sleep(0.02)
    require(out["status"] == "ok" and out["result"]["words"] == 2, "Slot release")
    return {
        "worker_rss_kib": rss // 1024,
        "until_exit_ms": elapsed * 1000,
        "slot_recovered": True,
        "code": "invalid_reference" if withdraw else response["error"]["code"],
    }


async def run():
    from PIL import Image, ImageDraw

    models = root() / "models"
    start = time.monotonic()
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
    ):
        folder = Path(td)
        (folder / "models").mkdir()
        for name in ("e5-small", "yolos-int8", "tesseract-fast"):
            (folder / "models" / name).symlink_to((models / name).resolve(strict=True))
        picture = folder / "test.png"
        image = Image.new("RGB", (1024, 768), "white")
        ImageDraw.Draw(image).text(
            (40, 60), "session-right", fill="black", font_size=38
        )
        image.save(picture)
        policies = [
            {
                "MODEL_POOL_CONSUMER": "catalogue",
                "MODEL_POOL_EXCLUDE": "detect_objects",
            },
            {"MODEL_POOL_CONSUMER": "notes", "MODEL_POOL_EXCLUDE": "embed"},
        ]
        tokens = []
        versions = []
        for i, settings in enumerate(policies):
            with patch.dict(os.environ, **settings):
                file = folder / f"input{i}.txt"
                file.write_text(
                    ["session-left secret", "session-right private note"][i]
                )
                tokens.append(grant(file, ttl=1800)["file_ref"])
                versions.append(fingerprint())
        private = [td, *tokens, "session-left", "session-right"]
        rounds = []
        async with (
            connect(policies[0], private) as a,
            connect(policies[1], private) as b,
        ):
            for _ in range(CYCLES):
                counts = await asyncio.gather(
                    exercise(a, *tokens, 2), exercise(b, *reversed(tokens), 3)
                )
                row = {"counts": counts, "embed": await cancel(a, b, tokens[1])}
                for key in ("vision", "revocation", "ocr_revocation"):
                    row[key] = await image_trial(
                        b,
                        a,
                        policies[1],
                        picture,
                        private,
                        tokens[0],
                        key,
                    )
                rounds.append(row)
        for settings, token, engine in zip(policies, tokens, versions, strict=True):
            with patch.dict(os.environ, **settings):
                revoke(token)
                require(fingerprint() == engine, "Drift")
        return {
            "adapter": digest(Path(__file__)),
            "helper": digest(HERE / "isolation_probe.py"),
            "engines": versions,
            "protocol": VERSION,
            "seconds": time.monotonic() - start,
            "rounds": rounds,
            "marker_disclosures": 0,
            "scope": "Two trusted launchers sharing the same store. Only stdout replies checked. Revocation suppresses the result on return, it does not cancel active work.",
        }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
