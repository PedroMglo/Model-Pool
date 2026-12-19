"""Screen a fixed, synthetic matrix workload on an explicitly selected JAX backend."""

import argparse
import hashlib
import json
from time import perf_counter

SIZES = (512, 2048, 4096)
DEFAULT_ITERATIONS = 5
SEED = 18


def _ms(start):
    return (perf_counter() - start) * 1000


def _case(jax, np, device, compiled_matmul, size, iterations):
    started = perf_counter()
    rng = np.random.default_rng(SEED)
    lhs, rhs = (
        rng.integers(-32, 33, (size, size), dtype=np.int16).astype(np.float32) / 64
        for _ in range(2)
    )
    generation_ms = _ms(started)

    started = perf_counter()
    left = jax.device_put(lhs, device).block_until_ready()
    right = jax.device_put(rhs, device).block_until_ready()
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
    output = np.asarray(result)
    result_staging_ms = _ms(started)
    rows = np.linspace(0, size - 1, num=17, dtype=int)
    cols = (rows * 37 + 19) % size
    expected = np.einsum("ij,ij->i", lhs[rows].astype(np.float64), rhs[:, cols].T)
    if not np.isfinite(output).all():
        raise ValueError(f"Non-finite output for size {size}")
    max_error = float(np.max(np.abs(output[rows, cols] - expected)))
    if max_error > 1e-4:
        raise ValueError(f"Reference validation failed for size {size}")

    fingerprint = hashlib.sha256(lhs)
    fingerprint.update(rhs)
    return {
        "size": size,
        "input_sha256": fingerprint.hexdigest(),
        "generation_ms": generation_ms,
        "input_staging_ms": input_staging_ms,
        "compilation_ms": compilation_ms,
        "computation_ms": computation_ms,
        "result_staging_ms": result_staging_ms,
        "validated_cells": len(rows),
        "max_absolute_error": max_error,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("cpu", "gpu", "tpu"), required=True)
    parser.add_argument("--size", type=int, choices=SIZES)
    parser.add_argument(
        "--iterations", type=int, choices=(5, 64), default=DEFAULT_ITERATIONS
    )
    args = parser.parse_args(argv)

    started = perf_counter()
    import jax
    import jax.numpy as jnp
    import jaxlib
    import numpy as np

    devices = jax.devices(args.backend)
    device = devices[0]
    initialization_ms = _ms(started)
    if device.platform != args.backend:
        raise RuntimeError("The requested backend was not assigned")

    @jax.jit
    def matmul(lhs, rhs):
        return jnp.matmul(lhs, rhs, precision=jax.lax.Precision.HIGHEST)

    started = perf_counter()
    sizes = (args.size,) if args.size else SIZES
    cases = [_case(jax, np, device, matmul, size, args.iterations) for size in sizes]
    print(
        json.dumps(
            {
                "fixture": "jax-fp32-matmul-v1",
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
