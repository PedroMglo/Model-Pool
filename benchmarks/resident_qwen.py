"""Replay the existing queue test with an owned, offline Qwen 0.6B process."""

import argparse
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
from unittest.mock import patch

import mixed_queue
import psutil

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from model_pool_mcp.catalog import root
from model_pool_mcp.provision import digest as file_digest

MODEL = "qwen3:0.6b"
MANIFEST = Path("manifests/registry.ollama.ai/library/qwen3/0.6b")
URL = "http://127.0.0.1:11547"
SCHEDULE = ("baseline", "idle", "active", "active", "idle", "baseline")


def api(path, body=None):
    headers = {"Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    with build_opener(ProxyHandler({})).open(
        Request(URL + path, data=data, headers=headers), timeout=15
    ) as response:
        return json.load(response)


def load(prompt=None, *, keep_alive="5m"):
    body = {"model": MODEL, "stream": False, "keep_alive": keep_alive}
    if prompt is not None:
        body.update(
            prompt=prompt,
            think=False,
            options={
                "num_ctx": 2048,
                "num_gpu": 0,
                "num_thread": 4,
                "num_predict": 128,
            },
        )
    return api("/api/generate", body)


def model_state(expected):
    rows = api("/api/ps")["models"]
    require(len(rows) == 1, "Expected one resident model")
    row = rows[0]
    require(
        row["name"] == MODEL and row["digest"] == expected and row["size_vram"] == 0,
        "Unexpected resident model or device",
    )
    return {key: row[key] for key in ("name", "digest", "size", "size_vram", "details")}


@contextmanager
def ollama(source, home):
    manifest = source / MANIFEST
    expected = file_digest(manifest)
    declared = json.loads(manifest.read_text())
    store = home / "models"
    (store / MANIFEST).parent.mkdir(parents=True)
    shutil.copyfile(manifest, store / MANIFEST)
    blobs = store / "blobs"
    blobs.mkdir()
    for record in [declared["config"], *declared["layers"]]:
        value = record["digest"]
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", value), "Unknown blob digest")
        name = value.replace(":", "-")
        path = (source / "blobs" / name).resolve(strict=True)
        require(
            path.is_relative_to(source)
            and path.stat().st_size == record["size"]
            and file_digest(path) == value.split(":")[1],
            "Blob contents changed",
        )
        (blobs / name).symlink_to(path)

    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "OLLAMA_HOST": URL,
        "OLLAMA_MODELS": str(store),
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_NOPRUNE": "1",
        "OLLAMA_MAX_LOADED_MODELS": "1",
        "OLLAMA_NUM_PARALLEL": "1",
        "CUDA_VISIBLE_DEVICES": "-1",
        "ROCR_VISIBLE_DEVICES": "-1",
    }
    with (
        tempfile.TemporaryFile() as logs,
        subprocess.Popen(
            ["ollama", "serve"],
            env=env,
            stdout=logs,
            stderr=logs,
            start_new_session=True,
        ) as process,
    ):
        try:
            for _ in range(50):
                require(process.poll() is None, "Ollama exited at startup")
                try:
                    version = api("/api/version")["version"]
                    break
                except URLError:
                    time.sleep(0.1)
            else:
                raise ValueError("The isolated Ollama listener failed to start")
            yield process.pid, expected, version
        finally:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=10)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)


def resources(pid):
    if pid is None:
        return 0
    proc = psutil.Process(pid)
    total = 0
    for child in [proc, *proc.children(recursive=True)]:
        try:
            total += child.memory_info().rss
        except psutil.NoSuchProcess:
            pass
    return total // 1024


async def run(seconds, source):
    verify()
    isolation = network()
    model = (root() / "models/e5-small").resolve(strict=True)
    cpus = sorted(os.sched_getaffinity(0))[:4]
    require(len(cpus) == 4, "Four shared logical CPUs are required")
    previous = os.sched_getaffinity(0)
    os.sched_setaffinity(0, cpus)
    try:
        with tempfile.TemporaryDirectory(prefix="model-pool-qwen-") as directory:
            with ollama(source, Path(directory)) as (pid, expected, version):
                rows = []
                reference = None
                for mode in SCHEDULE:
                    if mode == "baseline":
                        require(load(keep_alive=0)["done"], "Qwen unload failed")
                        require(not api("/api/ps")["models"], "Qwen remained resident")
                        state = None
                    else:
                        require(
                            load("List ten ordinary colours.")["done"],
                            "Qwen warm-up failed",
                        )
                        state = model_state(expected)
                    telemetry = {
                        "qwen_requests": 0,
                        "qwen_tokens": 0,
                        "qwen_generation_ns": 0,
                    }
                    start = asyncio.Event()
                    stop = asyncio.Event()
                    samples = []
                    digests = []
                    finished = 0
                    drive = mixed_queue.drive

                    async def sample():
                        await start.wait()
                        while not stop.is_set():
                            samples.append(
                                (resources(pid), psutil.virtual_memory().available)
                            )
                            await asyncio.sleep(0.2)

                    async def generate():
                        await start.wait()
                        while not stop.is_set():
                            index = telemetry["qwen_requests"]
                            result = await asyncio.to_thread(
                                load,
                                f"List 40 distinct garden objects, one per line. Batch {index}.",
                            )
                            require(
                                result["done"] and result.get("eval_count", 0) > 0,
                                "Qwen load failed",
                            )
                            telemetry["qwen_requests"] += 1
                            telemetry["qwen_tokens"] += result["eval_count"]
                            telemetry["qwen_generation_ns"] += result["eval_duration"]

                    async def observed_drive(
                        client, started, request, signature, duration
                    ):
                        nonlocal finished
                        digests.append(signature)
                        if len(digests) == len(mixed_queue.OWNERS):
                            start.set()
                        try:
                            return await drive(
                                client, started, request, signature, duration
                            )
                        finally:
                            finished += 1
                            if finished == len(mixed_queue.OWNERS):
                                stop.set()

                    # Attach only to this replay. The recorded queue studies pin
                    # the original traffic module and must remain reproducible.
                    with patch.object(mixed_queue, "drive", observed_drive):
                        async with asyncio.TaskGroup() as tasks:
                            tasks.create_task(sample())
                            if mode == "active":
                                tasks.create_task(generate())
                            try:
                                traffic = await mixed_queue.exercise(
                                    model, queue=1, heavy=0, duration=seconds
                                )
                            finally:
                                stop.set()
                                start.set()
                    signatures = sorted(digests)
                    if reference is None:
                        reference = signatures
                    require(reference == signatures, "E5 vectors changed across arms")
                    require(
                        samples and all(r["served"] for r in traffic["consumers"]),
                        "Starvation or missing samples",
                    )
                    if mode == "active":
                        require(
                            telemetry["qwen_requests"] >= 2,
                            "Unproven overlapping inference",
                        )
                    if state is not None:
                        require(
                            model_state(expected) == state,
                            "Residency changed during load",
                        )
                    rows.append(
                        {
                            "mode": mode,
                            "resident": state,
                            "qwen_peak_tree_rss_kib": max(rss for rss, _ in samples),
                            "host_min_available_kib": min(
                                memory for _, memory in samples
                            )
                            // 1024,
                            **telemetry,
                            **traffic,
                        }
                    )
                    print(mode, "finished", flush=True, file=os.sys.stderr)
                require(
                    load(keep_alive=0)["done"] and not api("/api/ps")["models"],
                    "Qwen release failed",
                )
    finally:
        os.sched_setaffinity(0, previous)
    require(network() == isolation, "Network changed")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "traffic": digest(HERE / "mixed_queue.py"),
        "isolation": isolation,
        "ollama_version": version,
        "shared_logical_cpus": cpus,
        "duration_seconds_per_arm": seconds,
        "embedding_digests": reference,
        "released": not psutil.pid_exists(pid),
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama-models", type=Path, required=True)
    parser.add_argument(
        "--seconds", type=int, default=25, choices=range(15, 91), metavar="[15-90]"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.output.open("x") as stream:
        report = asyncio.run(run(args.seconds, args.ollama_models.resolve(strict=True)))
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
