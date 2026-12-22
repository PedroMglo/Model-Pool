"""Bounded consumer retries on a shared inference slot. No external service."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

from check import HERE, digest, require
from isolation_probe import VERSION, connect, request
from isolation_soak import MARKERS, NAMES

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BLOCKS = 45
INTERVAL = 20
EXCLUDE = ["stats", "literal", "embed"]
LIMIT = 40
WAIT = 1000


def job(i, token):
    args = (
        request(token)
        if i == 2
        else {
            "capabilities": ["embed"],
            "inputs": {
                "embedding_role": "passage",
                "texts": [
                    MARKERS[i]
                    + " "
                    + ("basket of apples" if i == 0 else "sailing the ocean")
                ],
            },
        }
    )
    args["policy"] = {
        "max_steps": 1,
        "max_threads": 1,
        "max_mib": 2048,
        "max_seconds": LIMIT,
    }
    return args


def result(out, i):
    run = out["execution"]
    require(
        out["status"] == "ok"
        and run["steps_used"] == 1
        and not run["generative_calls"]
        and out["result_evidence"]
        and run["models_loaded"] == int(i != 2),
        "Trace",
    )
    if i == 2:
        require(out["result"]["words"] == 4, "Word count")
    else:
        vectors = out["result"]["vectors"]
        require(
            len(vectors) == 1
            and len(vectors[0]) == 384
            and abs(math.hypot(*vectors[0]) - 1) < 1e-4,
            "Embedding",
        )
    return seal(out["result"])


def denied(out, reason):
    require(
        out.get("error", {}).get("code") == reason
        and not out.get("result")
        and not out.get("evidence")
        and not out["failure_trace"]["charged_steps"]
        and not out["execution"]["models_loaded"],
        "Admission " + reason,
    )


async def contend(client, i, token, expected):
    req = job(i, token)
    started = time.monotonic()
    busy = 0
    while True:
        seconds = int(LIMIT - (time.monotonic() - started))
        if seconds < 1:
            return {"ok": False, "busy": busy, "seconds": time.monotonic() - started}
        req["policy"]["max_seconds"] = seconds
        out = await client.tool("analyze", request=req)
        if out["status"] == "ok":
            require(result(out, i) == expected, "Cross-client response")
            elapsed = time.monotonic() - started
            require(elapsed < LIMIT, "Total budget")
            return {
                "ok": True,
                "busy": busy,
                "seconds": elapsed,
                "peak": out["execution"].get("peak_tree_rss_kib", 0),
            }
        denied(out, "busy")
        require(out["error"]["retryable"], "Retry flag")
        busy += 1
        await asyncio.sleep(0.05)


def summary(rows):
    elapsed = sorted(r["seconds"] for r in rows)
    return {
        "served": sum(r["ok"] for r in rows),
        "first_attempt": sum(r["ok"] and not r["busy"] for r in rows),
        "busy": sum(r["busy"] for r in rows),
        "max_busy": max(r["busy"] for r in rows),
        "p95_seconds": elapsed[math.ceil(0.95 * len(rows)) - 1],
        "p50_seconds": elapsed[math.ceil(0.5 * len(rows)) - 1],
        "max_seconds": max(elapsed),
        "peak_kib": max(r.get("peak", 0) for r in rows),
    }


async def run(probe=False):
    model = (root() / "models/e5-small").resolve(strict=True)
    envs = [
        {
            "MODEL_POOL_CONSUMER": name,
            "MODEL_POOL_EXCLUDE": exclude,
            "MODEL_POOL_WAIT_MS": str(WAIT),
        }
        for name, exclude in zip(NAMES, EXCLUDE, strict=True)
    ]
    count = 2 if probe else BLOCKS
    with (
        tempfile.TemporaryDirectory() as td,
        tempfile.TemporaryFile() as logs,
        patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
    ):
        folder = Path(td)
        (folder / "models").mkdir()
        (folder / "models/e5-small").symlink_to(model)
        state = verify_artifacts("e5-small")
        require(state["status"] == "ok", "Weights")
        paths = []
        versions = []
        private = [td, *MARKERS]
        samples = [[] for _ in NAMES]
        for i, settings in enumerate(envs):
            path = folder / f"source-{i}.txt"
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
            expected = []
            for i, client in enumerate(sessions):
                with patch.dict(os.environ, **envs[i]):
                    token = grant(paths[i], ttl=120)["file_ref"]
                private.append(token)
                req = job(i, token)
                plan = await client.tool("preview", request=req)
                require(
                    plan["status"] == "preview" and not plan["execution"]["steps"],
                    "Plan",
                )
                expected.append(result(await client.tool("analyze", request=req), i))
                with patch.dict(os.environ, **envs[i]):
                    revoke(token)
            require(len(set(expected)) == 3, "Distinct controls")
            start = time.monotonic()
            for step in range(count):
                tokens = []
                for i, settings in enumerate(envs):
                    with patch.dict(os.environ, **settings):
                        tokens.append(grant(paths[i], ttl=120)["file_ref"])
                private.extend(tokens)
                for i, client in enumerate(sessions):
                    info = await client.tool("capabilities")
                    require(
                        info["admission"]["exclude"] == [EXCLUDE[i]]
                        and info["admission"]["wait_ms"] == WAIT,
                        "Policy",
                    )
                    denied(
                        await client.tool(
                            "analyze", request=request(tokens[(i + 1 + step % 2) % 3])
                        ),
                        "invalid_reference",
                    )
                denied(
                    await sessions[2].tool("analyze", request=job(0, None)), "excluded"
                )
                # Rotate submission order. Measure first attempts and bounded retries separately.
                order = [(step + j) % 3 for j in range(3)]
                outcomes = await asyncio.gather(
                    *(contend(sessions[i], i, tokens[i], expected[i]) for i in order)
                )
                for i, row in zip(order, outcomes, strict=True):
                    samples[i].append(row)
                    with patch.dict(os.environ, **envs[i]):
                        revoke(tokens[i])
                    denied(
                        await sessions[i].tool("analyze", request=request(tokens[i])),
                        "invalid_reference",
                    )
                print(step + 1, file=sys.stderr, flush=True)
                if not probe:
                    await asyncio.sleep(
                        max(0, start + (step + 1) * INTERVAL - time.monotonic())
                    )
            elapsed = time.monotonic() - start
        logs.seek(0)
        markers = [s.encode() for s in private]
        size = 0
        for line in logs:
            size += len(line)
            require(not any(m in line for m in markers), "Private marker on stderr")
        for version, settings in zip(versions, envs, strict=True):
            with patch.dict(os.environ, **settings):
                require(version == fingerprint(), "Drift")
        return {
            "adapter": digest(Path(__file__)),
            "helpers": {
                k: digest(HERE / k) for k in ("isolation_soak.py", "isolation_probe.py")
            },
            "engines": versions,
            "protocol": VERSION,
            "model": state["revision"],
            "blocks": count,
            "interval": INTERVAL,
            "seconds": elapsed,
            "deadline_seconds": LIMIT,
            "wait_ms": WAIT,
            "cross_denied": count * 3,
            "revoked_denied": count * 3,
            "excluded_denied": count,
            "private_markers_disclosed": 0,
            "stderr_bytes_checked": size,
            "clients": [summary(rows) for rows in samples],
            "scope": "Two E5 clients and one count-only client. Independent warm-up controls, rotating simultaneous order, consumer retries only uncharged busy after 50 ms, original deadline retained. Synthetic markers on stdout and stderr. No FIFO guarantee.",
        }


if __name__ == "__main__":
    require(sys.argv[1:] in (["probe"], ["trial"]), "Mode")
    print(
        json.dumps(asyncio.run(run(sys.argv[1] == "probe")), indent=2, allow_nan=False)
    )
