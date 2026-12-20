"""Prepare and verify the same bounded capacity fixture on approved T4 providers."""

import hashlib
from pathlib import Path

from model_pool_mcp.compute.contracts import (
    Alternative,
    Implementation,
    RoutingDecision,
    TensorCapacityMeasurement,
    Workload,
)
from scripts import t4_capacity_fixture

SOURCE_SHA256 = "014fab6c0572a410fd7206f165492df72448ade62acbd1c53fe6324b3d5ccb40"


def prepare():
    workload = Workload(
        capability="matrix-multiply",
        workload_class=t4_capacity_fixture.FIXTURE,
        size=t4_capacity_fixture.BATCH,
        unit="items",
        precision="fp32",
        visibility="synthetic",
    )
    source = Path(t4_capacity_fixture.__file__).read_bytes()
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError("The reviewed T4 capacity payload changed")
    expected = t4_capacity_fixture.reference()

    def decide(target):
        return RoutingDecision(
            alternatives=(
                Alternative(
                    implementation=Implementation(
                        implementation_id=t4_capacity_fixture.FIXTURE,
                        capability=workload.capability,
                        engine="pytorch",
                        device_kind="gpu",
                        precision=workload.precision,
                    ),
                    target=target,
                ),
            ),
            selected_index=0,
            rationale="operator-approved-provider-pilot",
        )

    def measure(stdout, _):
        report = TensorCapacityMeasurement.model_validate_json(stdout)
        if (report.input_sha256, report.sample_sha256) != expected:
            raise ValueError(
                "The GPU report disagrees with the local input and reference"
            )
        return report, report.pipeline_ms

    return workload, source.decode(), decide, measure
