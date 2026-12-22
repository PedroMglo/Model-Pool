"""Equal demand per consumer with a changing batch mix and unequal connections."""

import asyncio
import json
import os
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

import mixed_queue as base
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_inference import denied
from isolation_probe import VERSION, connect
from isolation_soak import MARKERS, NAMES
from saturation import CAP, describe

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

ORDER = ((0, 0), (1, 0), (1, 1), (0, 1))
WAIT = 15000
PLAN = HERE / "variable-queue-plan.json"


def freeze():
    verify()
    state = verify_artifacts("e5-small")
    require(state["status"] == "ok", "Model")
    return {
        "protocol": VERSION,
        "launcher": fingerprint(),
        "model": state["revision"],
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "mixed_queue.py",
                "saturation.py",
                "check.py",
                "isolation_inference.py",
                "isolation_probe.py",
                "isolation_soak.py",
                "disconnected_trial.py",
            )
        },
        "isolation": network(),
        "order": [list(x) for x in ORDER],
        "owners": base.OWNERS,
        "queue_ms": WAIT,
        "policy": base.request(0, False)["policy"],
        "sizes": [1, base.BATCH],
        "workload": "Two connections for A and one for B. Each offers exactly four single requests and four batches of eight. Each connection switches size halfway through its own stream, no synchronisation or retry. Rotate queue policy and initial heavy owner. Verify against six serial controls per window and retain refusals. Compare time to serve each consumer, time through common demand and total time. Loopback only. No throughput guarantee.",
    }


def loads(idx, first):
    n = 2 if base.OWNERS[idx] == 0 else 4
    heavy = base.OWNERS[idx] == first
    return [heavy] * n + [not heavy] * n


def summarize(records):
    consumers = []
    for owner in (0, 1):
        rows = sorted(
            (
                r
                for i, stream in enumerate(records)
                if base.OWNERS[i] == owner
                for r in stream
            ),
            key=lambda r: r["end"],
        )
        end = rows[-1]["end"]
        served = [r for r in rows if r["ok"]]
        consumers.append(
            {
                **describe(rows, end),
                "finish": end,
                "vectors": sum(r["size"] for r in served),
                "operation_ms": sum(r["operation_ms"] for r in served),
                "deadline_overruns": sum(r["seconds"] > CAP for r in rows),
                "peak_kib": max(r["peak_kib"] for r in rows),
            }
        )
    common = min(c["finish"] for c in consumers)
    for owner, c in enumerate(consumers):
        c["served_until_first_finish"] = sum(
            r["ok"] and r["end"] <= common
            for i, s in enumerate(records)
            if base.OWNERS[i] == owner
            for r in s
        )
    return consumers


async def drive(client, idx, first, expected, start):
    rows = []
    for heavy in loads(idx, first):
        req = base.request(idx, heavy)
        count = len(req["inputs"]["texts"])
        t = time.monotonic()
        out = await client.tool("analyze", request=req)
        end = time.monotonic()
        ok = out["status"] == "ok"
        ms = peak = 0
        if ok:
            key, ms, peak = base.check_output(out, count)
            require(key == expected[idx, heavy], "Vector mismatch")
        else:
            denied(out, "busy")
            require(out["error"]["retryable"], "Retry flag")
        rows.append(
            {
                "ok": ok,
                "size": count,
                "end": end - start,
                "seconds": end - t,
                "operation_ms": ms,
                "peak_kib": peak,
            }
        )
    return rows


async def exercise(model, queue, first):
    with (
        tempfile.TemporaryDirectory() as home,
        tempfile.TemporaryFile() as logs,
        patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
    ):
        folder = Path(home) / "models"
        folder.mkdir()
        (folder / "e5-small").symlink_to(model)
        state = verify_artifacts("e5-small")
        require(state["status"] == "ok", "Model")
        private = [home, *MARKERS, str(HERE.parent)]
        clients, engines, configs, expected = [], [], [], {}
        launch = asyncio.create_subprocess_exec

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=logs, **kwargs)

        async with AsyncExitStack() as stack:
            for i, owner in enumerate(base.OWNERS):
                env = {
                    "MODEL_POOL_CONSUMER": NAMES[owner],
                    "MODEL_POOL_QUEUE_MS": str(WAIT),
                    "MODEL_POOL_QUEUE_PER_CONSUMER": str(queue),
                    "MODEL_POOL_EXCLUDE": ["stats", "count"][owner],
                }
                configs.append(env)
                with patch.dict(os.environ, **env):
                    engines.append(fingerprint())
                with patch.object(asyncio, "create_subprocess_exec", logged):
                    client = await stack.enter_async_context(connect(env, private))
                clients.append(client)
                adm = (await client.tool("capabilities"))["admission"]
                require(
                    adm["exclude"] == [env["MODEL_POOL_EXCLUDE"]]
                    and adm["queue_per_consumer"] == bool(queue)
                    and adm["queue_ms"] == WAIT
                    and not adm["wait_ms"],
                    "Admission",
                )
                for heavy in (False, True):
                    req = base.request(i, heavy)
                    plan = await client.tool("preview", request=req)
                    require(
                        plan["status"] == "preview" and not plan["execution"]["steps"],
                        "Plan",
                    )
                    result = await client.tool("analyze", request=req)
                    expected[i, heavy] = base.check_output(
                        result, len(req["inputs"]["texts"])
                    )[0]
            require(len(set(expected.values())) == 6, "Indistinct controls")
            start = time.monotonic()
            records = await asyncio.gather(
                *(drive(c, i, first, expected, start) for i, c in enumerate(clients))
            )
            elapsed = time.monotonic() - start
        size = logs.tell()
        logs.seek(0)
        require(
            not any(s.encode() in line for line in logs for s in private),
            "Log disclosure",
        )
        for version, settings in zip(engines, configs, strict=True):
            with patch.dict(os.environ, **settings):
                require(fingerprint() == version, "Drift")
        return {
            "per_consumer": bool(queue),
            "first_heavy": first,
            "engines": engines,
            "model": state["revision"],
            "elapsed": elapsed,
            "connections": records,
            "consumers": summarize(records),
            "serial_controls": len(expected),
            "stderr_bytes": size,
            "markers_disclosed": 0,
        }


async def main():
    pin = freeze()
    require(pin == json.loads(PLAN.read_text()), "Plan")
    model = (root() / "models/e5-small").resolve(strict=True)
    windows = []
    for queue, first in ORDER:
        row = await exercise(model, queue, first)
        require(row["model"] == pin["model"], "Revision")
        for earlier in windows:
            if earlier["per_consumer"] == bool(queue):
                require(row["engines"] == earlier["engines"], "Environment")
        windows.append(row)
        print(queue, first, "finished", file=sys.stderr, flush=True)
    require(freeze() == pin, "Drift")
    return {"plan": digest(PLAN), "runs": windows}


if __name__ == "__main__":
    require(sys.argv[1:] in (["plan"], ["run"]), "Action")
    print(
        json.dumps(
            freeze() if sys.argv[1] == "plan" else asyncio.run(main()),
            indent=2,
            allow_nan=False,
        )
    )
