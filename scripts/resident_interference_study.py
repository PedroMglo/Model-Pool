"""Pair a local CPU control with a bounded burst on an owned CUDA E5 worker."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from select import select
from time import perf_counter

import psutil

from model_pool_mcp.catalog import candidate, root
from model_pool_mcp.compute.local_cuda import (
    cuda_runtime_status,
    cuda_worker_released,
    probe_cuda,
)
from model_pool_mcp.onnx_cuda import CudaEngine, encode_passages, padded_embeddings
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.service import execution_slot
from scripts.e5_cuda_study import MODEL_ID, THREADS
from scripts.e5_inputs import fixture_texts
from scripts.t4_benchmark import local_sample

REPETITIONS = 36


def _gpu_worker(snapshot):
    files = {Path(name).name: name for name in candidate(MODEL_ID)["files"]}
    engine = CudaEngine(snapshot, THREADS, files)
    tokens = encode_passages(engine.tokenizer, fixture_texts(16, 11), "passage")
    reference = padded_embeddings(engine, tokens, "passage")
    started = perf_counter()
    print(json.dumps({"started": started}), flush=True)
    for _ in range(REPETITIONS):
        answer = padded_embeddings(engine, tokens, "passage")
        if answer["vectors"] != reference["vectors"]:
            raise RuntimeError("The fixed GPU output changed during the burst")
    print(json.dumps({"finished": perf_counter(), "batches": REPETITIONS}), flush=True)


def _owned_result(process):
    if not select([process.stdout], [], [], 15)[0]:
        raise subprocess.TimeoutExpired("Resident E5 initialization", 15)
    ready = json.loads(process.stdout.readline())
    if "started" not in ready:
        raise RuntimeError("The GPU worker did not report readiness")
    if process.poll() is not None:
        raise RuntimeError("The GPU burst already ended")
    busy_device = probe_cuda()
    if busy_device.free_mib < 2048:
        raise RuntimeError("The owned GPU workload would exceed the reserved headroom")
    overlapping_started = perf_counter()
    overlapping = local_sample("small")
    overlapping_ended = perf_counter()
    remainder, _ = process.communicate(timeout=30)
    if process.returncode:
        raise RuntimeError("The burst failed")
    burst = json.loads(remainder)
    overlap = max(
        0.0,
        min(burst["finished"], overlapping_ended)
        - max(ready["started"], overlapping_started),
    )
    return {
        "overlapping_cpu": overlapping,
        "overlap_seconds": overlap,
        "gpu_batches": burst["batches"],
        "gpu_active_seconds": burst["finished"] - ready["started"],
        "free_mib_while_occupied": busy_device.free_mib,
    }


def run(store, output):
    if not store.is_dir() or output.exists() or not output.parent.is_dir():
        raise ValueError("Use an existing study store and an unused output path")
    verified = verify_artifacts(MODEL_ID)
    if verified["status"] != "ok":
        raise ValueError("The installed E5 snapshot could not be verified")
    snapshot = root() / "models" / MODEL_ID / "snapshot"
    original_model_home = os.environ.get("MODEL_POOL_HOME")
    os.environ["MODEL_POOL_HOME"] = str(store.resolve())
    try:
        with execution_slot():
            if cuda_runtime_status() != "active":
                raise ValueError("The RTX is not passively active")
            device = probe_cuda()
            if (
                device.busy
                or device.free_mib < 4096
                or psutil.virtual_memory().available < 6 * 2**30
            ):
                raise ValueError(
                    "Existing CUDA work or insufficient host/device headroom"
                )
            environment = {
                **os.environ,
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "CUDA_VISIBLE_DEVICES": "0",
            }
            with subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "scripts.resident_interference_study",
                    "--worker",
                    str(snapshot),
                ],
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as worker:
                try:
                    result = _owned_result(worker)
                finally:
                    if worker.poll() is None:
                        worker.terminate()
                        try:
                            worker.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            worker.kill()
                            worker.wait()
                    released = (
                        cuda_runtime_status() == "suspended"
                        or cuda_worker_released(worker.pid)
                    )
            baseline = local_sample("small")
    finally:
        if original_model_home is None:
            os.environ.pop("MODEL_POOL_HOME", None)
        else:
            os.environ["MODEL_POOL_HOME"] = original_model_home
    result["baseline_cpu"] = baseline
    result["source"] = "measured-local"
    result["e5_revision"] = verified["revision"]
    result["admission"] = device.model_dump(mode="json")
    result["release_verified"] = released
    concurrent = result["overlapping_cpu"]
    correct = (
        baseline.get("outcome") == concurrent.get("outcome") == "completed"
        and baseline["prediction_digest"] == concurrent["prediction_digest"]
        and baseline["data_digest"] == concurrent["data_digest"]
        and result["overlap_seconds"] > 0
        and released
    )
    result["validation_passed"] = correct
    if correct:
        key = "request_to_release_ms"
        result["cpu_end_to_end_delta_ms"] = (
            concurrent["phases"][key] - baseline["phases"][key]
        )
    with output.open("x") as stream:
        json.dump(result, stream, indent=2)
    return 0 if correct else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        _gpu_worker(args.worker)
        return 0
    if args.store is None or args.output is None:
        parser.error("--store and --output are required")
    return run(args.store, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
