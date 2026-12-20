"""One bounded FP32 batched product with a known three-buffer VRAM footprint."""

import hashlib
import json
from time import perf_counter

FIXTURE = "torch-fp32-bmm-capacity-v1"
BATCH = 54
SIZE = 4096
REPETITIONS = 8
SEED = 18
CHECKS_PER_MATRIX = 17
GIB = 2**30
WORKING_BYTES = 3 * BATCH * SIZE**2 * 4
MINIMUM_FREE_BYTES = WORKING_BYTES + 2 * GIB


def operands(np, batch_index, size):
    rng = np.random.default_rng(np.random.SeedSequence((SEED, batch_index)))
    return tuple(rng.integers(-32, 33, (size, size), dtype=np.int16) for _ in range(2))


def check_indices(np, size):
    rows = np.linspace(0, size - 1, CHECKS_PER_MATRIX, dtype=np.int64)
    return rows, np.remainder(rows * 37 + 19, size)


def update_reference(np, digest, left, right, picks):
    for array in (left, right):
        digest.update(array.astype("<i2", copy=False))
    rows, columns = picks
    return (
        np.einsum("ij,ij->i", left[rows].astype(np.int64), right[:, columns].T) / 4096
    )


def reference():
    import numpy as np

    digest = hashlib.sha256()
    picks = check_indices(np, SIZE)
    expected = [
        update_reference(np, digest, *operands(np, index, SIZE), picks)
        for index in range(BATCH)
    ]
    return digest.hexdigest(), hashlib.sha256(
        np.asarray(expected, dtype="<f4")
    ).hexdigest()


def run(*, backend="cuda", batch=BATCH, size=SIZE, repetitions=REPETITIONS):
    started = perf_counter()
    import numpy as np
    import torch

    gpu = backend == "cuda"
    torch.set_num_threads(1)
    torch.set_float32_matmul_precision("highest")
    if gpu:
        if (batch, size, repetitions) != (BATCH, SIZE, REPETITIONS):
            raise ValueError("Unreviewed CUDA workload shape")
        if torch.cuda.device_count() != 1:
            raise ValueError("Exactly one accessible GPU is required")
        hardware = torch.cuda.get_device_name(0)
        free_bytes, total_bytes = torch.cuda.mem_get_info(0)
        if hardware not in ("Tesla T4", "NVIDIA T4") or free_bytes < MINIMUM_FREE_BYTES:
            raise ValueError(
                "The exact T4 or required free device memory is unavailable"
            )
        torch.cuda.reset_peak_memory_stats()
    else:
        if backend != "cpu" or not 1 <= batch <= 4 or not 17 <= size <= 256:
            raise ValueError("CPU mode is a small validation control")
        hardware, free_bytes, total_bytes = "cpu", None, None
    init_ms = (perf_counter() - started) * 1000

    stage_started = perf_counter()
    left, right, output = (
        torch.empty((batch, size, size), dtype=torch.float32, device=backend)
        for _ in range(3)
    )
    picks = check_indices(np, size)
    digest = hashlib.sha256()
    expected = []
    generation_ms = transfer_ms = 0.0
    for index in range(batch):
        phase = perf_counter()
        a, b = operands(np, index, size)
        expected.append(update_reference(np, digest, a, b, picks))
        a = a.astype(np.float32) / 64
        b = b.astype(np.float32) / 64
        generation_ms += (perf_counter() - phase) * 1000
        phase = perf_counter()
        left[index].copy_(torch.from_numpy(a))
        right[index].copy_(torch.from_numpy(b))
        transfer_ms += (perf_counter() - phase) * 1000
    if gpu:
        torch.cuda.synchronize()
    staging_ms = (perf_counter() - stage_started) * 1000

    device_ms, compute_ms = [], []
    for _ in range(repetitions):
        if gpu:
            start_event = torch.cuda.Event(enable_timing=True)
            end_event = torch.cuda.Event(enable_timing=True)
            start_event.record()
        phase = perf_counter()
        torch.bmm(left, right, out=output)
        if gpu:
            end_event.record()
            end_event.synchronize()
            device_ms.append(start_event.elapsed_time(end_event))
        compute_ms.append((perf_counter() - phase) * 1000)

    phase = perf_counter()
    rows, columns = (torch.as_tensor(pick, device=backend) for pick in picks)
    actual = output[:, rows, columns].cpu().numpy()
    target = np.asarray(expected, dtype="<f4")
    error = float(np.max(np.abs(actual - target)))
    if not np.isfinite(error) or error != 0:
        raise ValueError("Sampled outputs failed the independent FP64 reference")
    verification_ms = (perf_counter() - phase) * 1000
    return {
        "fixture": FIXTURE,
        "backend": backend,
        "hardware": hardware,
        "pytorch": torch.__version__,
        "numpy": np.__version__,
        "cuda": torch.version.cuda,
        "batch": batch,
        "size": size,
        "repetitions": repetitions,
        "seed": SEED,
        "precision": "fp32",
        "input_sha256": digest.hexdigest(),
        "sample_sha256": hashlib.sha256(actual.astype("<f4", copy=False)).hexdigest(),
        "validated_cells": actual.size,
        "max_absolute_error": error,
        "working_bytes": left.nbytes + right.nbytes + output.nbytes,
        "free_before_bytes": free_bytes,
        "total_device_bytes": total_bytes,
        "peak_tensor_bytes": torch.cuda.max_memory_allocated() if gpu else None,
        "peak_reserved_bytes": torch.cuda.max_memory_reserved() if gpu else None,
        "init_ms": init_ms,
        "staging_ms": staging_ms,
        "generation_ms": generation_ms,
        "transfer_ms": transfer_ms,
        "compute_ms": compute_ms,
        "device_ms": device_ms,
        "verification_ms": verification_ms,
        "pipeline_ms": (perf_counter() - started) * 1000,
    }


if __name__ == "__main__":
    print(json.dumps(run(), allow_nan=False))
