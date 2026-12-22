"""Compare synthetic invalid argument handling across two installed MCP builds."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import connect

ROOT = HERE.parent / "artifacts/benchmarks/v1"
STAGES = ("audioinfo", "toolprivacy")
WAIT_MS = 1000
MARKERS = ("synthetic-a-516", "synthetic-b-924")


def cases(marker):
    invalid = {"file_type": marker}
    return {
        "ask": {"instruction": "metadata", "inputs": invalid},
        "analyze": {"request": {"inputs": invalid}},
        "preview": {"request": {"prompt": marker}},
        "specialized": {"request": {"inputs": {marker: 1}}},
        "classify": {"text": "test", "labels": marker},
        "verify_claim": {"claim": "test", "evidence": [marker]},
        "embed": {"texts": marker, "role": "passage"},
        "rerank": {"query": "test", "passages": marker},
        "inspect_python": {"code": {marker: True}},
    }


async def exercise(i, directory, ready):
    marker = MARKERS[i]
    events = directory / str(i)
    settings = {
        "MODEL_POOL_CONSUMER": f"probe-{i}",
        "MODEL_POOL_WAIT_MS": str(WAIT_MS),
        "MODEL_POOL_TEST_EVENTS": str(events),
        "PYTHONPATH": str(HERE / "observation"),
    }
    echoed = details = 0
    prompts = cases(marker)
    async with connect(settings, [MARKERS[1 - i]]) as client:
        ready[i].set()
        await asyncio.wait_for(ready[1 - i].wait(), timeout=20)
        for name, args in prompts.items():
            await client.send("tools/call", {"name": name, "arguments": args})
            result = (await client.receive())["result"]
            require(
                result["isError"]
                and not result.get("structuredContent")
                and result["content"][0]["text"],
                "Expected a tool error",
            )
            message = json.dumps(result)
            echoed += marker in message
            details += "input_value" in message
        out = await client.tool("inspect_python", code="x = 1")
        require(
            out["status"] == "ok" and not any(m in json.dumps(out) for m in MARKERS),
            "Recovery",
        )
    labels = events.read_text().splitlines()
    require(
        labels.count("server") == 1
        and labels.count("worker") == 1
        and set(labels) <= {"started", "server", "worker"},
        "Execution",
    )
    return {
        "rejected": len(prompts),
        "echoed": echoed,
        "input_details": details,
        "recovered": True,
        "workers": labels.count("worker"),
    }


async def installed(stage):
    wheel = ROOT / f"rebuilt-{stage}" / "model_pool_mcp-0.5.1-py3-none-any.whl"
    record = json.loads((HERE / "results" / f"offline-{stage}.json").read_bytes())
    count = check_install(wheel, record["installation"]["candidate"]["wheel"])
    ready = [asyncio.Event(), asyncio.Event()]
    with tempfile.TemporaryDirectory(dir=ROOT / "toolprivacy") as temp:
        results = await asyncio.gather(
            *(exercise(i, Path(temp), ready) for i in range(2))
        )
    return {
        "wheel": digest(wheel),
        "files": count,
        "mcp": version("mcp"),
        "consumers": results,
    }


def compare():
    verify()
    settings = {
        **os.environ,
        "PYTHONPATH": str(HERE),
        "MODEL_POOL_HOME": str(ROOT / "toolprivacy/empty"),
    }
    arms = {}
    for stage in STAGES:
        run = subprocess.run(
            [
                ROOT / stage / "validator/env/bin/python",
                Path(__file__).resolve(),
                stage,
            ],
            capture_output=True,
            env=settings,
            timeout=90,
            check=True,
        )
        require(not any(m.encode() in run.stderr for m in MARKERS), "Marker on stderr")
        arms[stage] = {**json.loads(run.stdout), "stderr_marker": False}
    require(len({v["mcp"] for v in arms.values()}) == 1, "SDK mismatch")
    require(
        all(
            r["echoed"] == r["input_details"] == 0
            for r in arms["toolprivacy"]["consumers"]
        ),
        "Echo",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "client": digest(HERE / "isolation_probe.py"),
        "wait_ms": WAIT_MS,
        "observer": digest(HERE / "observation/sitecustomize.py"),
        "tools": sorted(cases(MARKERS[0])),
        "arms": arms,
        "scope": "Two concurrent local stdio consumers per build. One malformed argument set per tool. Only synthetic markers, normal logging. Excludes malformed JSON-RPC envelopes.",
    }


if __name__ == "__main__":
    network()
    if len(sys.argv) == 2 and sys.argv[1] in STAGES:
        print(json.dumps(asyncio.run(installed(sys.argv[1]))))
    elif len(sys.argv) == 1:
        print(json.dumps(compare(), indent=2))
    else:
        raise SystemExit("Run without arguments")
