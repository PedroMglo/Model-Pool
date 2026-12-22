"""Rotate revoked grants across three persistent stdio servers under contention."""

import asyncio
import json
import os
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

import psutil
from check import HERE, digest, require
from isolation_probe import ROUNDS, VERSION, connect, exercise, request

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

BLOCKS = 180
INTERVAL = 5
NAMES = ["books", "events", "catalogue"]
POLICIES = ["stats", "embed", "literal"]
MARKERS = ["private-shelf-712", "private-date-912", "private-price-518"]


async def run(probe):
    blocks = 2 if probe else BLOCKS
    start = time.monotonic()
    with (
        tempfile.TemporaryDirectory() as td,
        tempfile.TemporaryFile() as logs,
        patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
    ):
        envs = [
            {"MODEL_POOL_CONSUMER": k, "MODEL_POOL_EXCLUDE": v}
            for k, v in zip(NAMES, POLICIES, strict=True)
        ]
        paths = []
        versions = []
        private = [td, *MARKERS]
        samples = [[] for _ in NAMES]
        for i, settings in enumerate(envs):
            path = Path(td) / f"doc-{i}.txt"
            path.write_text(" ".join([MARKERS[i]] * (i + 2)))
            paths.append(path)
            with patch.dict(os.environ, **settings):
                versions.append(fingerprint())
        async with AsyncExitStack() as stack:
            sessions = []
            launch = asyncio.create_subprocess_exec

            async def logged(*args, **kw):
                return await launch(*args, stderr=logs, **kw)

            with patch.object(asyncio, "create_subprocess_exec", logged):
                for settings in envs:
                    sessions.append(
                        await stack.enter_async_context(connect(settings, private))
                    )
            processes = [psutil.Process(s.process.pid) for s in sessions]
            begin = time.monotonic()
            for step in range(blocks):
                before = time.monotonic()
                tokens = []
                for path, settings in zip(paths, envs, strict=True):
                    with patch.dict(os.environ, **settings):
                        tokens.append(grant(path, ttl=180)["file_ref"])
                private.extend(tokens)
                for session, policy in zip(sessions, POLICIES, strict=True):
                    info = await session.tool("capabilities")
                    require(
                        info["admission"]["exclude"] == [policy]
                        and info["storage_path"] is None,
                        "Policy drift",
                    )
                rows = await asyncio.gather(
                    *(
                        exercise(s, tokens[i], tokens[(i + 1 + step % 2) % 3], i + 2)
                        for i, s in enumerate(sessions)
                    )
                )
                for i, (token, settings) in enumerate(zip(tokens, envs, strict=True)):
                    with patch.dict(os.environ, **settings):
                        revoke(token)
                    for name in ("preview", "analyze"):
                        out = await sessions[i].tool(name, request=request(token))
                        require(
                            out["error"]["code"] == "invalid_reference"
                            and not out.get("result")
                            and not out.get("evidence")
                            and not out["failure_trace"]["charged_steps"],
                            "Retained authority",
                        )
                    samples[i].append(
                        {**rows[i], "rss": processes[i].memory_info().rss}
                    )
                print(step + 1, file=sys.stderr, flush=True)
                require(time.monotonic() - before < 120, "Block deadline")
                if not probe:
                    await asyncio.sleep(
                        max(0, begin + INTERVAL * (step + 1) - time.monotonic())
                    )
            elapsed = time.monotonic() - begin
        logs.seek(0)
        markers = [s.encode() for s in private]
        size = 0
        # Check whole lines after shutdown including rotated and expired grants.
        for line in logs:
            size += len(line)
            require(not any(m in line for m in markers), "Private marker on stderr")
        for version, settings in zip(versions, envs, strict=True):
            with patch.dict(os.environ, **settings):
                require(version == fingerprint(), "Drift")
        summary = []
        for rows in samples:
            rss = [r["rss"] for r in rows]
            summary.append(
                {
                    **{
                        k: sum(r[k] for r in rows)
                        for k in ("ok", "busy", "cross_denied")
                    },
                    "revoked_denied": 2 * blocks,
                    "min_served_per_block": min(r["ok"] for r in rows),
                    "max_block_p95_ms": max(r["p95_ms"] for r in rows),
                    "rss_bytes": {"first": rss[0], "last": rss[-1], "max": max(rss)},
                }
            )
        return {
            "adapter": digest(Path(__file__)),
            "helper": digest(HERE / "isolation_probe.py"),
            "engines": versions,
            "protocol": VERSION,
            "blocks": blocks,
            "requests_per_block_per_client": ROUNDS,
            "policy_checks": 3 * blocks,
            "seconds": elapsed,
            "total_seconds": time.monotonic() - start,
            "stderr_bytes_checked": size,
            "marker_disclosures": 0,
            "clients": summary,
            "scope": "Trusted launchers. Three persistent servers, separate policies, synthetic files, one admission slot. Rotate all grants each block. Synchronous revocation between requests. Check stdout and stderr for grant, file and directory markers. No inference weights.",
        }


if __name__ == "__main__":
    require(sys.argv[1:] in (["probe"], ["trial"]), "Mode")
    print(
        json.dumps(asyncio.run(run(sys.argv[1] == "probe")), indent=2, allow_nan=False)
    )
