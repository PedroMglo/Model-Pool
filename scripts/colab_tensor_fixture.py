"""Colab allowlist and result validation for the local JAX comparison fixture."""

import hashlib
import json
from pathlib import Path

from model_pool_mcp.compute.contracts import TensorProbeMeasurement, Workload

FIXTURE = Path(__file__).with_name("jax_tensor_study.py")
SOURCE_SHA256 = "e293b71214114f742ec4124195b47e662d3dae75491feb1e9d5715bf1dfeae43"
INPUT_SHA256 = "d7c780bb9a640646b1a5e126579c6aea97288d0e2ab17963d1e612c42a131358"
FIXTURE_ID = "jax-fp32-matmul-v1"
SIZE = 4096
ITERATIONS = 64
WORKLOAD = Workload(
    capability="matrix-multiply",
    workload_class="jax-matmul-4096",
    size=ITERATIONS,
    unit="items",
    visibility="synthetic",
    precision="fp32-highest",
)


def fixture_source():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("The reviewed JAX fixture changed")
    definitions, _, _ = raw.decode().rpartition('if __name__ == "__main__":')
    return (
        definitions
        + f'main(["--backend", "tpu", "--size", "{SIZE}", "--iterations", "{ITERATIONS}"])\n'
    )


def measure_fixture(stdout):
    report = json.loads(stdout)
    (case,) = report["cases"]
    if (
        report["fixture"] != FIXTURE_ID
        or report["backend"] != "tpu"
        or report["device"].lower() not in ("tpu v5e", "tpu v5 lite")
        or report["backend_device_count"] != 1
        or report["jax_version"] != "0.11.2"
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
        numpy_version=report["numpy_version"],
        precision=report["precision"],
        initialization_ms=report["initialization_ms"],
        cases_wall_ms=report["cases_wall_ms"],
        **case,
    )
    if measurement.max_absolute_error > 1e-4:
        raise ValueError("The tensor result exceeded the reference tolerance")
    return measurement, measurement.initialization_ms + measurement.cases_wall_ms
