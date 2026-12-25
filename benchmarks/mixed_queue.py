"""Queue crossover with different request costs and a shared local CPU slot."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path
from statistics import median
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_inference import denied
from isolation_probe import VERSION, connect
from isolation_soak import MARKERS, NAMES
from saturation import CAP, describe, fairness, task

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

SECONDS = 90
SCHEDULE = [(0, 0), (1, 0), (1, 1), (0, 1)]
OWNERS = [0, 0, 1]
BATCH = 8


def request(index, heavy):
    req = task(index)
    if heavy:
        req["inputs"]["texts"] = [
            f"{MARKERS[index]} {j} " + "the blue boat sailed across the sea " * 34
            for j in range(BATCH)
        ]
    return req


def check_output(out, count):
    run = out["execution"]
    require(
        out["status"] == "ok"
        and run["steps"] == ["embed"]
        and not run["generative_calls"]
        and run["models_loaded"] == 1
        and out["result_evidence"]
        and len(out["operations"]) == 1,
        "Trace",
    )
    vectors = out["result"]["vectors"]
    require(
        len(vectors) == count
        and len({seal(v) for v in vectors}) == count
        and all(len(v) == 384 and abs(math.hypot(*v) - 1) < 1e-4 for v in vectors),
        "Incomplete embeddings",
    )
    ms = out["operations"][0]["elapsed_ms"]
    require(0 < ms <= run["elapsed_ms"] + 1 and run["peak_tree_rss_kib"] > 0, "Cost")
    return seal(out["result"]), ms, run["peak_tree_rss_kib"]


async def drive(client, start, req, expected, duration):
    rows = []
    count = len(req["inputs"]["texts"])
    while (tick := time.monotonic()) < start + duration:
        out = await client.tool("analyze", request=req)
        end = time.monotonic()
        ok = out["status"] == "ok"
        ms = peak = 0
        if ok:
            signature, ms, peak = check_output(out, count)
            require(signature == expected, "Vector mismatch")
        else:
            denied(out, "busy")
            require(out["error"]["retryable"], "No retry flag")
        rows.append(
            {
                "ok": ok,
                "seconds": end - tick,
                "end": end - start,
                "operation_ms": ms,
                "peak_kib": peak,
            }
        )
    return rows


def metrics(rows, duration, count):
    result = describe(sorted(rows, key=lambda r: r["end"]), duration)
    times = [r["operation_ms"] for r in rows if r["ok"] and r["end"] <= duration]
    return {
        **result,
        "batch": count,
        "vectors": len(times) * count,
        "operation_ms": sum(times),
        "p50_operation_ms": median(times) if times else None,
        "peak_kib": max(r["peak_kib"] for r in rows),
    }


async def exercise(model, queue, heavy, duration, *, observe=None):
    requests = [request(i, owner == heavy) for i, owner in enumerate(OWNERS)]
    configs = [
        {
            "MODEL_POOL_CONSUMER": NAMES[owner],
            "MODEL_POOL_QUEUE_MS": "15000",
            "MODEL_POOL_QUEUE_PER_CONSUMER": str(queue),
            "MODEL_POOL_EXCLUDE": ["stats", "count"][owner],
        }
        for owner in OWNERS
    ]
    with (
        tempfile.TemporaryDirectory() as td,
        tempfile.TemporaryFile() as logs,
        patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
    ):
        folder = Path(td) / "models"
        folder.mkdir()
        (folder / "e5-small").symlink_to(model)
        state = verify_artifacts("e5-small")
        require(state["status"] == "ok", "Weights")
        versions, clients, expected, warmup = [], [], [], []
        private = [td, *MARKERS, str(HERE.parent)]
        async with AsyncExitStack() as stack:
            launch = asyncio.create_subprocess_exec

            async def logged(*args, **kwargs):
                return await launch(*args, stderr=logs, **kwargs)

            with patch.object(asyncio, "create_subprocess_exec", logged):
                for env in configs:
                    with patch.dict(os.environ, **env):
                        versions.append(fingerprint())
                    clients.append(
                        await stack.enter_async_context(connect(env, private))
                    )
            for client, req, env in zip(clients, requests, configs, strict=True):
                admission = (await client.tool("capabilities"))["admission"]
                require(
                    admission["exclude"] == [env["MODEL_POOL_EXCLUDE"]]
                    and admission["queue_per_consumer"] == bool(queue)
                    and admission["queue_ms"] == 15000
                    and not admission["wait_ms"],
                    "Admission",
                )
                plan = await client.tool("preview", request=req)
                require(
                    plan["status"] == "preview" and not plan["execution"]["steps"],
                    "Plan",
                )
                signature, ms, _ = check_output(
                    await client.tool("analyze", request=req),
                    len(req["inputs"]["texts"]),
                )
                expected.append(signature)
                warmup.append(ms)
            require(len(set(expected)) == len(clients), "Mixed inputs")
            if observe is not None:
                await stack.enter_async_context(observe(expected))
            start = time.monotonic()
            records = await asyncio.gather(
                *(
                    drive(c, start, requests[i], expected[i], duration)
                    for i, c in enumerate(clients)
                )
            )
            elapsed = time.monotonic() - start
        logs.seek(0)
        size = 0
        for line in logs:
            size += len(line)
            require(not any(s.encode() in line for s in private), "Log disclosure")
        for version, settings in zip(versions, configs, strict=True):
            with patch.dict(os.environ, **settings):
                require(fingerprint() == version, "Drift")
        consumers = [
            metrics(
                [
                    r
                    for i, rows in enumerate(records)
                    if OWNERS[i] == owner
                    for r in rows
                ],
                duration,
                BATCH if owner == heavy else 1,
            )
            for owner in (0, 1)
        ]
        return {
            "per_consumer": bool(queue),
            "heavy": heavy,
            "engines": versions,
            "model": state["revision"],
            "warmup_operation_ms": warmup,
            "elapsed": elapsed,
            "stderr_bytes": size,
            "markers_disclosed": 0,
            "connections": records,
            "consumers": consumers,
            "jain_requests": fairness([r["served"] for r in consumers]),
            "jain_operation_ms": fairness([r["operation_ms"] for r in consumers]),
        }


async def main(probe):
    verify()
    isolation = network()
    model = (root() / "models/e5-small").resolve(strict=True)
    duration = 1 if probe else SECONDS
    runs = []
    for queue, heavy in SCHEDULE[:1] if probe else SCHEDULE:
        runs.append(await exercise(model, queue, heavy, duration))
        print(queue, heavy, "finished", file=sys.stderr, flush=True)
    require(network() == isolation, "Network")
    return {
        "protocol": VERSION,
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "isolation_inference.py",
                "isolation_soak.py",
                "saturation.py",
            )
        },
        "isolation": isolation,
        "duration": duration,
        "deadline": CAP,
        "connections_per_consumer": [2, 1],
        "queue_ms": 15000,
        "runs": runs,
        "scope": "Synthetic crossover. Single E5 CPU slot. One short text vs eight long ones. Independent serial warmups. Only responses within the window count. Operation wall time excludes queue wait and is not CPU accounting. Each ordering observed once.",
    }


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["probe"]), "Arguments")
    print(json.dumps(asyncio.run(main(len(sys.argv) > 1)), indent=2, allow_nan=False))
