"""Offline before/after check of local wakeup denial during MCP initialization."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import VERSION, Client

ROOT = HERE.parent / "artifacts/benchmarks/v1"
STAGES = ("toolprivacy", "stdio-start")
COMMANDS = {"module": ["model_pool_mcp.server"], "cli": ["model_pool_mcp.cli", "serve"]}
LIMIT = 4 * 1024**2
RESPONSE = 3
CLOSE = 1
NOTICE = b"stdio_unavailable: local worker notification failed. Check thread and Unix socket pair availability."


async def close(process):
    process.stdin.close()
    try:
        await asyncio.wait_for(process.wait(), CLOSE)
        return "exited"
    except TimeoutError:
        if process.returncode is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(process.wait(), CLOSE)
            return "terminated"
        except TimeoutError:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await asyncio.wait_for(process.wait(), CLOSE)
            return "killed"


async def one(command, deny, folder):
    events = folder / "events"
    env = {
        **os.environ,
        "PYTHONPATH": str(HERE / "stdio_observer"),
        "MODEL_POOL_TEST_WAKEUP": "deny" if deny else "normal",
        "MODEL_POOL_TEST_EVENTS": str(events),
        "MODEL_POOL_HOME": str(folder),
        "MODEL_POOL_CONSUMER": "stdio-start",
    }
    start = time.monotonic()
    with (folder / "stderr").open("xb") as err:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            *COMMANDS[command],
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=err,
            limit=LIMIT,
            env=env,
        )
        stage = "initialize"
        try:
            async with asyncio.timeout(RESPONSE):
                c = Client(proc, [])
                await c.send(
                    "initialize",
                    {
                        "protocolVersion": VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "offline-check", "version": "1"},
                    },
                )
                first = await proc.stdout.readline()
                if first:
                    reply = json.loads(first)
                    require(
                        reply["id"] == c.seq
                        and reply["result"]["protocolVersion"] == VERSION,
                        "Handshake",
                    )
                    stage = "capabilities"
                    await c.send("notifications/initialized", {}, True)
                    out = await c.tool("capabilities")
                    require(out["storage_path"] is None, "Storage disclosure")
                    outcome = "ok"
                else:
                    outcome = "eof"
        except TimeoutError:
            outcome = "timeout"
        finally:
            elapsed = time.monotonic() - start
            cleanup = await close(proc)
    errors = (folder / "stderr").read_bytes()
    require(b"synthetic-private-diagnostic" not in errors, "Exception detail")
    labels = events.read_text().splitlines() if events.exists() else []
    require(
        all(v == "denied" for v in labels) and bool(labels) == deny, "Fault injection"
    )
    return {
        "stage": stage,
        "outcome": outcome,
        "cleanup": cleanup,
        "returncode": proc.returncode,
        "denied": len(labels),
        "safe_notice": errors.strip() == NOTICE,
        "seconds": elapsed,
    }


async def installed(stage):
    wheel = ROOT / f"rebuilt-{stage}" / "model_pool_mcp-0.5.1-py3-none-any.whl"
    record = json.loads((HERE / "results" / f"offline-{stage}.json").read_bytes())
    count = check_install(wheel, record["installation"]["candidate"]["wheel"])
    trials = {}
    for command in COMMANDS:
        group = {}
        for case in ("normal", "denied", "recovery"):
            with tempfile.TemporaryDirectory(dir=ROOT / "stdio-start") as folder:
                group[case] = await one(command, case == "denied", Path(folder))
        trials[command] = group
    return {"wheel": digest(wheel), "files": count, "commands": trials}


def check(results):
    require(set(results) == set(STAGES), "Missing build")
    for stage, data in results.items():
        require(set(data["commands"]) == set(COMMANDS), "Missing entry point")
        for group in data["commands"].values():
            require(set(group) == {"normal", "denied", "recovery"}, "Missing control")
            for key in ("normal", "recovery"):
                r = group[key]
                require(
                    r["stage"] == "capabilities"
                    and r["outcome"] == "ok"
                    and r["cleanup"] == "exited"
                    and r["returncode"] == 0
                    and not r["denied"]
                    and not r["safe_notice"],
                    "Control",
                )
            r = group["denied"]
            require(r["stage"] == "initialize" and r["denied"] > 0, "Denial")
            if stage == STAGES[0]:
                require(r["outcome"] == "timeout" and not r["safe_notice"], "Baseline")
            else:
                require(
                    r["outcome"] == "eof"
                    and r["safe_notice"]
                    and r["returncode"] == 1
                    and r["cleanup"] == "exited"
                    and r["seconds"] < RESPONSE,
                    "Startup error",
                )


def compare():
    verify()
    builds = {}
    for stage in STAGES:
        run = subprocess.run(
            [
                ROOT / stage / "validator/env/bin/python",
                Path(__file__).resolve(),
                stage,
            ],
            check=True,
            stdout=subprocess.PIPE,
            timeout=60,
        )
        builds[stage] = json.loads(run.stdout)
    check(builds)
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "injection": digest(HERE / "stdio_observer/sitecustomize.py"),
        "client": digest(HERE / "isolation_probe.py"),
        "network": network(),
        "buffer_bytes": LIMIT,
        "response_seconds": RESPONSE,
        "close_seconds": CLOSE,
        "builds": builds,
        "scope": "Two Linux stdio entry points. Simulated EPERM on worker notification only. Clean launch before and after each injection. No inference or external routes. Not a test of mid-session permission changes.",
    }


if __name__ == "__main__":
    network()
    if len(sys.argv) == 2 and sys.argv[1] in STAGES:
        print(json.dumps(asyncio.run(installed(sys.argv[1]))))
    elif len(sys.argv) == 1:
        print(json.dumps(compare(), indent=2))
    else:
        raise SystemExit("Run without arguments")
