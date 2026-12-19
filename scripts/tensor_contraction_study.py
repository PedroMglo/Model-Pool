"""Screen two contraction paths for a bounded synthetic CPU matrix chain."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from statistics import median
from time import perf_counter

import psutil

from model_pool_mcp.service import execution_slot, get_int

EQUATION = "ab,bc,cd->ad"
SEED = 18
A, B, C, D = 32, 256, 4096, 256
REPETITIONS = 5
RELATIVE_RESIDUAL_LIMIT = 5e-6
PATHS = {
    "compute": ([(0, 1), (0, 1)], (A, C), A * B * C + A * C * D),
    "memory": ([(1, 2), (0, 1)], (B, D), B * C * D + A * B * D),
}


def screen(strategy):
    initialization = perf_counter()
    import numpy as np

    initialization_ms = (perf_counter() - initialization) * 1000
    preparation = perf_counter()
    generator = np.random.default_rng(SEED)
    operands = [
        generator.standard_normal(shape, dtype=np.float32)
        for shape in ((A, B), (B, C), (C, D))
    ]
    initialization_data_ms = (perf_counter() - preparation) * 1000
    steps, shape, multiply_accumulates = PATHS[strategy]
    planning = perf_counter()
    path, _ = np.einsum_path(EQUATION, *operands, optimize=["einsum_path", *steps])
    planning_ms = (perf_counter() - planning) * 1000
    timings_ms = []
    for _ in range(REPETITIONS):
        started = perf_counter()
        answer = np.einsum(EQUATION, *operands, optimize=path)
        timings_ms.append((perf_counter() - started) * 1000)
    compute_rss = getrusage(RUSAGE_SELF).ru_maxrss

    validation = perf_counter()
    left, middle, right = (operand.astype(np.float64) for operand in operands)
    reference = left @ (middle @ right)
    difference = answer.astype(np.float64) - reference
    norm = float(np.linalg.norm(reference))
    residual = float(np.linalg.norm(difference) / norm)
    validation_ms = (perf_counter() - validation) * 1000
    fingerprint = hashlib.sha256()
    for operand in operands:
        fingerprint.update(operand.astype("<f4", copy=False).tobytes())
    return {
        "fixture": "synthetic-rectangular-chain-v1",
        "input_source": "synthetic",
        "evidence_source": "measured-local",
        "equation": EQUATION,
        "axis_sizes": dict(zip("abcd", (A, B, C, D), strict=True)),
        "path": path,
        "path_objective": strategy,
        "seed": SEED,
        "precision": str(answer.dtype),
        "numpy_version": np.__version__,
        "input_sha256": fingerprint.hexdigest(),
        "estimated_multiply_accumulates": multiply_accumulates,
        "logical_intermediate_bytes": shape[0] * shape[1] * answer.dtype.itemsize,
        "peak_process_rss_before_reference_kib": compute_rss,
        "initialization_ms": initialization_ms,
        "data_preparation_ms": initialization_data_ms,
        "planning_ms": planning_ms,
        "device_transfer_ms": None,
        "compilation_ms": None,
        "synchronized_compute_ms": timings_ms,
        "median_compute_ms": median(timings_ms),
        "validation_ms": validation_ms,
        "relative_residual": residual,
        "relative_residual_limit": RELATIVE_RESIDUAL_LIMIT,
        "max_absolute_error": float(np.max(np.abs(difference))),
        "reference_frobenius_norm": norm,
        "observed_frobenius_norm": float(np.linalg.norm(answer.astype(np.float64))),
        "validation_passed": bool(
            np.isfinite(answer).all()
            and answer.shape == (A, D)
            and answer.dtype == np.float32
            and residual <= RELATIVE_RESIDUAL_LIMIT
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", required=True, choices=tuple(PATHS))
    parser.add_argument(
        "--home", type=Path, help="Existing store whose CPU worker lock is reused"
    )
    args = parser.parse_args(argv)
    if args.home is not None:
        if not args.home.is_dir():
            parser.error("--home must be an existing directory")
        os.environ["MODEL_POOL_HOME"] = str(args.home.resolve())
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    with execution_slot():
        if psutil.virtual_memory().available < (reserve + 256) * 2**20:
            parser.exit(1, "The CPU memory reserve would be exceeded\n")
        result = screen(args.path)
    print(json.dumps(result, indent=2))
    return 0 if result["validation_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
