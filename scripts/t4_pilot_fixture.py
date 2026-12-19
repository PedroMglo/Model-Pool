"""Fixed synthetic T4 fixture and tracker shared by the supervised pilots."""

import hashlib
import json
import math
import re
from pathlib import Path

from model_pool_mcp.compute.contracts import (
    Alternative,
    Implementation,
    NotebookMeasurement,
    RoutingDecision,
    Workload,
)

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "examples/compute/kaggle-t4-qualification.ipynb"
)
FIXTURE_SHA256 = "60ea3e70b69f33478681ee48b1921071c080ae8da22c2c53370a649b29b4a97e"
IMPLEMENTATION = "model-pool-t4-binary-classification-v1"
WORKLOAD = Workload(
    capability="classify-synthetic-fixture",
    workload_class="synthetic-t4-binary-classification",
    size=2560,
    unit="items",
    visibility="synthetic",
    precision="fp32",
)


def fixture_source():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError("The reviewed notebook changed")
    (cell,) = [cell for cell in json.loads(raw)["cells"] if cell["cell_type"] == "code"]
    return "".join(cell["source"]).replace(
        'PROFILE = "kaggle-t4-x2"', 'PROFILE = "colab-t4"', 1
    )


def pilot_decision(target):
    return RoutingDecision(
        alternatives=(
            Alternative(
                implementation=Implementation(
                    implementation_id=IMPLEMENTATION,
                    capability=WORKLOAD.capability,
                    engine="pytorch",
                    device_kind="gpu",
                    precision="fp32",
                ),
                target=target,
            ),
        ),
        selected_index=0,
        rationale="operator-approved-provider-pilot",
    )


def measure_fixture(stdout, confirmation_source, assignment_ms):
    report = json.loads(stdout)
    (row,) = report["results"]
    if (
        report["fixture"] != IMPLEMENTATION
        or report["profile"] != "colab-t4"
        or report["data"] != "synthetic"
        or (report["train_samples"], report["test_samples"]) != (2048, 512)
        or row["device"] != "cuda:0"
        or "T4" not in row["hardware"]
        or row["held_out_accuracy"] < 0.90
    ):
        raise ValueError("The output did not match the reviewed T4 fixture")
    measurement = NotebookMeasurement(
        fixture_id=IMPLEMENTATION,
        engine_version=re.sub(r"[^a-z0-9._-]", "-", report["pytorch"].lower()),
        precision=report["precision"],
        confirmation_source=confirmation_source,
        held_out_accuracy=row["held_out_accuracy"],
        training_samples=report["train_samples"],
        held_out_samples=report["test_samples"],
        setup_ms=row["setup_wall_seconds"] * 1000,
        computation_wall_ms=row["computation_wall_seconds"] * 1000,
        device_stream_elapsed_ms=row["gpu_stream_elapsed_seconds"] * 1000,
        peak_tensor_bytes=row["peak_pytorch_tensor_bytes"],
        free_device_bytes_before=row["free_before_bytes"],
        total_device_bytes=row["total_device_bytes"],
        allocation_request_to_assignment_observation_ms=assignment_ms,
    )
    pipeline_ms = row["pipeline_wall_seconds"] * 1000
    if (
        not math.isfinite(pipeline_ms)
        or pipeline_ms < measurement.setup_ms + measurement.computation_wall_ms
    ):
        raise ValueError("Inconsistent fixture pipeline measurement")
    return measurement, pipeline_ms
