"""Allowlisted matrix fixture and result validation shared by the pilots."""

import hashlib
import json
import re
from pathlib import Path

from model_pool_mcp.compute.contracts import TensorProbeMeasurement, Workload

FIXTURE = Path(__file__).with_name("jax_tensor_study.py")
SOURCE_SHA256 = "9a41196ec7658a2b0c8269e5a4311534e7bd8b65be99abae2de8d5a24e552084"
INPUT_SHA256 = "d7c780bb9a640646b1a5e126579c6aea97288d0e2ab17963d1e612c42a131358"
FIXTURE_ID = "jax-fp32-matmul-v1"
SIZE = 4096
ITERATIONS = 64
JAX_VERSIONS = frozenset(("0.11.1", "0.11.2"))
DEVICE_NAMES = {
    "cpu": {"cpu"},
    "gpu": {"tesla-t4", "nvidia-t4"},
    "tpu": {"tpu-v5e", "tpu-v5-lite"},
}
WORKLOAD = Workload(
    capability="matrix-multiply",
    workload_class="jax-matmul-4096",
    size=ITERATIONS,
    unit="items",
    visibility="synthetic",
    precision="fp32-highest",
)


def fixture_source(backend="tpu"):
    if backend not in DEVICE_NAMES:
        raise ValueError("This backend is outside the reviewed matrix fixture")
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("The reviewed JAX fixture changed")
    definitions, _, _ = raw.decode().rpartition('if __name__ == "__main__":')
    return (
        definitions
        + f'main(["--backend", "{backend}", "--size", "{SIZE}", "--iterations", "{ITERATIONS}"])\n'
    )


def measure_fixture(stdout, *, backend="tpu", hardware=None):
    report = json.loads(stdout)
    (case,) = report["cases"]
    device = re.sub(r"[^a-z0-9._-]+", "-", report["device"].lower()).strip("-")
    if (
        report["fixture"] != FIXTURE_ID
        or report["backend"] != backend
        or device not in ({hardware} if hardware else DEVICE_NAMES[backend])
        or report["backend_device_count"] != 1
        or report["jax_version"] not in JAX_VERSIONS
        or report["jaxlib_version"] != report["jax_version"]
        or report["seed"] != 18
        or report["iterations"] != ITERATIONS
        or case["size"] != SIZE
        or case["input_sha256"] != INPUT_SHA256
        or len(case["computation_ms"]) != ITERATIONS
        or case["validated_cells"] != 17
    ):
        raise ValueError("The output did not match the reviewed JAX fixture")
    measurement = TensorProbeMeasurement(
        fixture_id=report["fixture"],
        jax_version=report["jax_version"],
        jaxlib_version=report["jaxlib_version"],
        numpy_version=report["numpy_version"],
        precision=report["precision"],
        initialization_ms=report["initialization_ms"],
        cases_wall_ms=report["cases_wall_ms"],
        **case,
    )
    if measurement.max_absolute_error > 1e-4:
        raise ValueError("The tensor result exceeded the reference tolerance")
    return measurement, measurement.initialization_ms + measurement.cases_wall_ms
