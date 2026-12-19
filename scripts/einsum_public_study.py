"""Screen the two published paths of one pinned Einsum Benchmark instance."""

import argparse
import hashlib
import io
import json
import pickle
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from statistics import median
from time import perf_counter

import numpy as np
import opt_einsum as oe

INSTANCE = "qc_maxcut_n28_r3_p3"
SHA256 = "78dafff81d0a6ed54c4f7c35c9f678a45f784aa86aa41fdd3aae62573072e3a3"
SOURCE = "https://zenodo.org/records/11477304"
TOLERANCE = 5e-6


class FixtureReader(pickle.Unpickler):
    """Load only the NumPy array constructors in the reviewed instance."""

    def find_class(self, module, name):
        if (module, name) not in {
            ("numpy.core.multiarray", "_reconstruct"),
            ("numpy", "ndarray"),
            ("numpy", "dtype"),
        }:
            raise pickle.UnpicklingError("Unknown fixture constructor")
        return super().find_class(module, name)


def measure(path, strategy):
    with path.open("rb") as source:
        fixture = source.read(1024 * 1024 + 1)
    if hashlib.sha256(fixture).hexdigest() != SHA256:
        raise ValueError("The reviewed instance checksum does not match")
    equation, tensors, paths, published_sum = FixtureReader(io.BytesIO(fixture)).load()
    path_info = paths[1 if strategy == "compute" else 0]
    steps = path_info[0]
    largest_intermediate_log2 = float(path_info[1])
    operations_log10 = float(path_info[2])
    if largest_intermediate_log2 > 23 or operations_log10 > 9.7:
        raise ValueError("The published path exceeds the local memory or compute bound")
    complex_values = any(np.iscomplexobj(tensor) for tensor in tensors)
    target_dtype = np.complex64 if complex_values else np.float32
    reference_dtype = np.complex128 if complex_values else np.float64
    values = [np.asarray(tensor, dtype=target_dtype) for tensor in tensors]
    started = perf_counter()
    expression = oe.contract_expression(
        equation,
        *(value.shape for value in values),
        optimize=steps,
    )
    planning_ms = (perf_counter() - started) * 1000
    timings = []
    for _ in range(5):
        started = perf_counter()
        observed = expression(*values, backend="numpy")
        timings.append((perf_counter() - started) * 1000)
    peak_rss = getrusage(RUSAGE_SELF).ru_maxrss
    reference = oe.contract(
        equation,
        *(np.asarray(tensor, dtype=reference_dtype) for tensor in tensors),
        optimize=paths[1][0],
    )
    norm = float(np.linalg.norm(reference))
    error = float(np.linalg.norm(observed.astype(reference_dtype) - reference)) / max(
        norm, 1e-300
    )
    total = complex(np.sum(observed, dtype=reference_dtype))
    reference_sum = complex(np.asarray(published_sum).item())
    sum_error = abs(total - reference_sum) / max(1, abs(reference_sum))
    return {
        "fixture": INSTANCE,
        "fixture_sha256": SHA256,
        "fixture_source": SOURCE,
        "evidence_source": "measured-local",
        "strategy": strategy,
        "numpy_version": np.__version__,
        "opt_einsum_version": oe.__version__,
        "precision": str(observed.dtype),
        "equation": equation,
        "path": steps,
        "estimated_largest_intermediate_log2_elements": largest_intermediate_log2,
        "estimated_operation_log10": operations_log10,
        "planning_ms": planning_ms,
        "median_compute_ms": median(timings),
        "compute_repetitions_ms": timings,
        "peak_process_rss_before_reference_kib": peak_rss,
        "transfer_ms": None,
        "compilation_ms": None,
        "fp64_reference_norm": norm,
        "relative_residual": error,
        "observed_sum": {"real": total.real, "imag": total.imag},
        "published_reference_sum": {
            "real": reference_sum.real,
            "imag": reference_sum.imag,
        },
        "relative_sum_error": sum_error,
        "validation_passed": bool(
            np.isfinite(observed).all()
            and error <= TOLERANCE
            and sum_error <= TOLERANCE
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--strategy", choices=("compute", "memory"), required=True)
    args = parser.parse_args(argv)
    result = measure(args.fixture, args.strategy)
    print(json.dumps(result, indent=2))
    return 0 if result["validation_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
