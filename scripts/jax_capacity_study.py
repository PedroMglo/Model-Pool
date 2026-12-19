"""Screen bounded synthetic matrix and vector workloads on the local CPU."""

import argparse
import hashlib
import json
from resource import RUSAGE_SELF, getrusage
from time import perf_counter

from scripts.jax_tensor_study import DEFAULT_ITERATIONS, SEED, SIZES, _ms


def _case(jax, np, device, compiled_matmul, size, iterations, batch, operation):
    case_started = perf_counter()
    started = perf_counter()
    rng = np.random.default_rng(SEED)
    columns = size if operation == "matmul" else 1
    lhs, rhs = (
        rng.integers(-32, 33, (batch, size, width), dtype=np.int16).astype(np.float32)
        / 64
        for width in (size, columns)
    )
    generation_ms = _ms(started)

    started = perf_counter()
    left = jax.device_put(lhs[0] if batch == 1 else lhs, device).block_until_ready()
    right = jax.device_put(rhs[0] if batch == 1 else rhs, device).block_until_ready()
    input_staging_ms = _ms(started)

    started = perf_counter()
    matmul = compiled_matmul.lower(left, right).compile()
    compilation_ms = _ms(started)

    computation_ms = []
    for _ in range(iterations):
        started = perf_counter()
        result = matmul(left, right).block_until_ready()
        computation_ms.append(_ms(started))

    started = perf_counter()
    output = np.asarray(result).reshape(batch, size, columns)
    result_staging_ms = _ms(started)
    rows = np.linspace(0, size - 1, num=17, dtype=int)
    cols = (rows * 37 + 19) % columns
    expected = np.einsum(
        "bri,bri->br",
        lhs[:, rows, :].astype(np.float64),
        rhs[:, :, cols].transpose(0, 2, 1),
    )
    if not np.isfinite(output).all():
        raise ValueError(f"Non-finite output for size {size}")
    max_error = float(np.max(np.abs(output[:, rows, cols] - expected)))
    if max_error > 1e-4:
        raise ValueError(f"Reference validation failed for size {size}")

    fingerprint = hashlib.sha256(lhs)
    fingerprint.update(rhs)
    memory = matmul.memory_analysis()
    return {
        "size": size,
        "batch": batch,
        "operation": operation,
        "input_sha256": fingerprint.hexdigest(),
        "generation_ms": generation_ms,
        "input_staging_ms": input_staging_ms,
        "compilation_ms": compilation_ms,
        "computation_ms": computation_ms,
        "result_staging_ms": result_staging_ms,
        "validated_cells": len(rows) * batch,
        "max_absolute_error": max_error,
        "case_wall_ms": _ms(case_started),
        "compiled_buffer_bytes": (
            memory.argument_size_in_bytes
            + memory.output_size_in_bytes
            + memory.temp_size_in_bytes
            - memory.alias_size_in_bytes
        )
        if memory is not None
        else None,
        "process_peak_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, choices=SIZES)
    parser.add_argument("--batch", type=int, choices=(1, 2, 4), default=1)
    parser.add_argument("--operation", choices=("matmul", "matvec"), default="matmul")
    parser.add_argument(
        "--iterations", type=int, choices=(5, 64), default=DEFAULT_ITERATIONS
    )
    args = parser.parse_args(argv)
    sizes = (args.size,) if args.size else SIZES
    if max(sizes) ** 2 * args.batch > max(SIZES) ** 2:
        parser.error("Select a smaller size for this batch")

    started = perf_counter()
    import jax
    import jax.numpy as jnp
    import jaxlib
    import numpy as np

    devices = jax.devices("cpu")
    device = devices[0]
    initialization_ms = _ms(started)
    if device.platform != "cpu":
        raise RuntimeError("CPU device was not assigned")

    @jax.jit
    def matmul(lhs, rhs):
        return jnp.matmul(lhs, rhs, precision=jax.lax.Precision.HIGHEST)

    started = perf_counter()
    cases = [
        _case(
            jax, np, device, matmul, size, args.iterations, args.batch, args.operation
        )
        for size in sizes
    ]
    print(
        json.dumps(
            {
                "fixture": (
                    "jax-fp32-matmul-v1"
                    if args.batch == 1 and args.operation == "matmul"
                    else "jax-fp32-batched-linear-v1"
                ),
                "backend": device.platform,
                "device": device.device_kind,
                "backend_device_count": len(devices),
                "jax_version": jax.__version__,
                "jaxlib_version": jaxlib.__version__,
                "numpy_version": np.__version__,
                "precision": "fp32-highest",
                "seed": SEED,
                "iterations": args.iterations,
                "initialization_ms": initialization_ms,
                "cases_wall_ms": _ms(started),
                "cases": cases,
            }
        )
    )


if __name__ == "__main__":
    main()
