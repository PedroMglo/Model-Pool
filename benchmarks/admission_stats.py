"""Isolate the P01 stats request from shared-store contention and test recovery."""

import asyncio
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.service import execution_slot

REQUEST = {"inputs": {"values": [1, 2, 3, 4, 5]}, "capabilities": ["stats"]}
ROUNDS = 12


async def run(home, separate):
    counts = Counter()
    async with server() as (client, protocol):

        async def sample(phase, *, preview=False, busy=False):
            response = await call(
                client, "preview" if preview else "analyze", {"request": REQUEST}
            )
            ex = response["execution"]
            require(
                home not in json.dumps(response)
                and ex["models_loaded"] == ex["generative_calls"] == 0
                and ex["steps"] == ([] if preview or busy else ["stats"]),
                "Unexpected execution",
            )
            if busy:
                trace = response["failure_trace"]
                require(
                    response["status"] == "error"
                    and response["error"]["code"] == trace["code"] == "busy"
                    and trace["phase"] == "admission"
                    and not trace["worker_attempts"]
                    and not trace["charged_steps"]
                    and not response.get("result")
                    and not response.get("evidence"),
                    "Admission failure not traced",
                )
            elif preview:
                require(response["status"] == "preview", "Preview blocked")
            else:
                result = response["result"]
                require(
                    response["status"] == "ok"
                    and (
                        result["count"],
                        result["sum"],
                        result["mean"],
                        result["median"],
                    )
                    == (5, 15, 3, 3)
                    and response["evidence"],
                    "Stats mismatch",
                )
            counts[phase + "/" + ("busy" if busy else response["status"])] += 1

        for _ in range(ROUNDS):
            await sample("idle")
            for name, native in (("general", False), ("native", True)):
                with execution_slot(native=native):
                    await sample(name, preview=True)
                    await sample(name, busy=separate == native)
                await sample("released")
    return {"protocol": protocol, "engine": fingerprint(), "counts": dict(counts)}


def report():
    verify()
    initial = network()
    results = {}
    for separate in (False, True):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ):
            for key in list(os.environ):
                if key.startswith("MODEL_POOL_"):
                    del os.environ[key]
            os.environ["MODEL_POOL_HOME"] = home
            if separate:
                os.environ["MODEL_POOL_NATIVE_SLOT"] = "1"
            results["separate" if separate else "default"] = asyncio.run(
                run(home, separate)
            )
    require(network() == initial, "Isolation changed")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {k: digest(HERE / k) for k in ("check.py", "disconnected_trial.py")},
        "isolation": initial,
        "rounds": ROUNDS,
        "tests": results,
        "scope": "Diagnostic only. Empty isolated store for each launch. A local holder locks one execution slot while an independent stdio server previews and analyzes the P01 statistics input. Recovery uses the same server after release. No waiting or automatic retries. Does not establish why a previous preflight failed.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
