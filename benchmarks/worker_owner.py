"""Drop the local server while an isolated inference process holds a loaded model."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import bitext
import psutil
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network

from examples.bounded_client import LocalPool, SessionFailure
from model_pool_mcp.provision import verify_artifacts

HOOK = HERE / "owner_observer"
REQUEST = {
    "inputs": {"texts": ["uma frase breve"], "embedding_role": "query"},
    "language": "pt",
    "capabilities": ["embed"],
    "policy": {"max_steps": 1, "max_threads": 1, "max_mib": 3500, "max_seconds": 30},
}


async def exercise(folder):
    signal = folder / "ready"
    async with LocalPool() as client, LocalPool() as other:
        client._env.update(
            PYTHONPATH=str(HOOK) + os.pathsep + client._env["PYTHONPATH"],
            MODEL_POOL_TEST_HOLD=str(signal),
        )
        await other.call("capabilities")
        preview = await client.call("preview", request=REQUEST)
        require(
            preview["status"] == "preview"
            and preview["planning"]["steps"] == ["embed"],
            "Planning",
        )
        server = client._proc
        task = asyncio.create_task(client.call("analyze", request=REQUEST))
        try:
            async with asyncio.timeout(25):
                while not signal.exists() or not signal.stat().st_size:
                    if task.done():
                        await task
                        raise ValueError("Missing intervention")
                    await asyncio.sleep(0.02)
            worker, helper = map(int, signal.read_text().split())
            family = psutil.Process(server.pid).children(recursive=True)
            processes = [
                next(p for p in family if p.pid == pid) for pid in (worker, helper)
            ]
            rss = processes[0].memory_info().rss
            require(
                os.getsid(worker) == os.getpgid(worker) == worker == os.getpgid(helper)
                and rss > 80 * 1024**2,
                "Worker group",
            )
            start = time.monotonic()
            server.kill()
            try:
                await task
            except SessionFailure as exc:
                require(
                    exc.phase == "analyze"
                    and exc.outcome == "unknown"
                    and exc.cause == "transport"
                    and client.sessions == 1
                    and client._proc is None,
                    "Unknown outcome",
                )
            else:
                raise ValueError("Unexpected response")
            require(server.returncode is not None, "Server still running")
            await asyncio.sleep(1)
            elapsed = time.monotonic() - start
            active = [p.is_running() for p in processes]
            require(elapsed < 3, "Missed observation window")
            healthy = await other.call("preview", request=REQUEST)
            require(
                healthy["status"] == "preview" and other.sessions == 1,
                "Second consumer",
            )
            async with asyncio.timeout(10):
                while any(p.is_running() for p in processes):
                    await asyncio.sleep(0.05)
            recovered = await client.call("analyze", request=REQUEST)
            require(
                client.sessions == 2
                and recovered["status"] == "ok"
                and recovered["execution"]["models_loaded"] == 1
                and recovered["evidence"][0]["provenance"]["model"] == "e5-small"
                and len(recovered["result"]["vectors"][0]) == 384,
                "Fresh session",
            )
            return {
                "worker_rss_kib": rss // 1024,
                "sample_after_kill_seconds": elapsed,
                "worker_present": active[0],
                "helper_present": active[1],
                "other_session": healthy["status"],
                "interrupted": "unknown",
                "fresh_session": recovered["status"],
                "sessions": client.sessions,
            }
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


def run(wheel):
    verify()
    isolation = network()
    sha = digest(wheel)
    files = check_install(wheel, sha)
    with bitext.store(["e5-small"]), tempfile.TemporaryDirectory() as folder:
        item = verify_artifacts("e5-small")
        require(
            item["status"] == "ok" and item["revision"] == bitext.PINS["e5-small"],
            "Model",
        )
        result = asyncio.run(exercise(Path(folder)))
    return {
        "protocol": LOCK,
        "wheel": sha,
        "files": files,
        "network": isolation,
        "revision": item["revision"],
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/worker_owner.py",
                "benchmarks/owner_observer/sitecustomize.py",
                "examples/bounded_client.py",
                "benchmarks/bitext.py",
                "benchmarks/context_migration.py",
            )
        },
        "result": result,
        "scope": "Local Linux, one server process lost after E5 returned a vector. Test sleep and helper limited to five seconds. Observation one second after cleanup. No production guarantee.",
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), sort_keys=True, indent=2))
