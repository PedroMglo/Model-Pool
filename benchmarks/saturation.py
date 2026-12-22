"""Equal-load consumer fairness under continuous CPU inference."""

import asyncio
import itertools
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
from isolation_inference import denied, job, result
from isolation_probe import VERSION, connect
from isolation_soak import MARKERS, NAMES

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

DURATION = 300
CAP = 20


def describe(rows, duration):
    completed = [r for r in rows if r["ok"] and r["end"] <= duration]
    times = sorted(r["seconds"] for r in completed)
    ends = [0, *(r["end"] for r in completed), duration]
    return {
        "attempts": len(rows),
        "served": len(completed),
        "busy": sum(not r["ok"] for r in rows),
        "drained": sum(r["ok"] and r["end"] > duration for r in rows),
        "p50": median(times) if times else None,
        "p95": times[math.ceil(0.95 * len(times)) - 1] if times else None,
        "longest_gap": max(b - a for a, b in itertools.pairwise(ends)),
        "longest_request": max(r["seconds"] for r in rows),
    }


def fairness(counts):
    return (
        sum(counts) ** 2 / (len(counts) * sum(x * x for x in counts))
        if any(counts)
        else None
    )


def task(i):
    base = job(0, None)
    base["inputs"]["texts"] = [MARKERS[i] + " green sailing boat"]
    base["policy"]["max_seconds"] = CAP
    return base


async def drive(client, start, i, expected):
    req = task(i)
    rows = []
    while (tick := time.monotonic()) < start + DURATION:
        out = await client.tool("analyze", request=req)
        end = time.monotonic()
        ok = out["status"] == "ok"
        if ok:
            require(result(out, 0) == expected, "Different vector")
        else:
            denied(out, "busy")
            require(out["error"]["retryable"], "Retry flag")
        rows.append({"ok": ok, "seconds": end - tick, "end": end - start})
    return rows


async def run(*, asymmetric=False):
    verify()
    model = (root() / "models/e5-small").resolve(strict=True)
    identities = [0, 0, 2] if asymmetric else [0, 1, 2]
    envs = [
        {
            "MODEL_POOL_CONSUMER": NAMES[index],
            "MODEL_POOL_EXCLUDE": ["stats", "literal", "count"][index],
        }
        for index in identities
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
        versions = []
        for env in envs:
            with patch.dict(os.environ, **env):
                versions.append(fingerprint())
        clients = []
        expected = []
        admissions = []
        private = [td, *MARKERS]
        async with AsyncExitStack() as stack:
            launch = asyncio.create_subprocess_exec

            async def logged(*args, **kwargs):
                return await launch(*args, stderr=logs, **kwargs)

            with patch.object(asyncio, "create_subprocess_exec", logged):
                for env in envs:
                    clients.append(
                        await stack.enter_async_context(connect(env, private))
                    )
            for i, client in enumerate(clients):
                admission = (await client.tool("capabilities"))["admission"]
                require(
                    admission["exclude"] == [envs[i]["MODEL_POOL_EXCLUDE"]], "Scope"
                )
                admissions.append(admission)
                plan = await client.tool("preview", request=task(i))
                require(
                    plan["status"] == "preview" and not plan["execution"]["steps"],
                    "Plan",
                )
                expected.append(
                    result(await client.tool("analyze", request=task(i)), 0)
                )
            require(len(set(expected)) == len(clients), "Distinct vectors")
            start = time.monotonic()
            records = await asyncio.gather(
                *(drive(c, start, i, expected[i]) for i, c in enumerate(clients))
            )
            elapsed = time.monotonic() - start
        logs.seek(0)
        size = 0
        for line in logs:
            size += len(line)
            require(not any(s.encode() in line for s in private), "Log disclosure")
        for version, settings in zip(versions, envs, strict=True):
            with patch.dict(os.environ, **settings):
                require(fingerprint() == version, "Drift")
        summaries = [describe(rows, DURATION) for rows in records]
        served = [r["served"] for r in summaries]
        consumers = [
            describe(
                sorted(
                    (
                        row
                        for i, rows in zip(identities, records, strict=True)
                        if i == owner
                        for row in rows
                    ),
                    key=lambda r: r["end"],
                ),
                DURATION,
            )
            for owner in sorted(set(identities))
        ]
        return {
            "adapter": digest(Path(__file__)),
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "check.py",
                    "isolation_inference.py",
                    "isolation_probe.py",
                    "isolation_soak.py",
                )
            },
            "lock": LOCK,
            "engines": versions,
            "protocol": VERSION,
            "admission": admissions,
            "model": state["revision"],
            "duration": DURATION,
            "elapsed": elapsed,
            "deadline": CAP,
            "clients": summaries,
            "jain": fairness(served),
            "concurrency": [identities.count(i) for i in sorted(set(identities))],
            "consumers": consumers,
            "consumer_jain": fairness([r["served"] for r in consumers]),
            "stderr_bytes": size,
            "markers_disclosed": 0,
            "scope": "Three trusted stdio processes, one E5 slot, one pending request each, no think time. Distinct signed-off warmup vectors. Only completions within 300 seconds count toward throughput. Include boundary gaps. Drained requests count separately. Synthetic probes, no universal scheduling guarantee.",
        }


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["asymmetric"]), "Unexpected arguments")
    print(
        json.dumps(
            asyncio.run(run(asymmetric=len(sys.argv) == 2)), indent=2, allow_nan=False
        )
    )
