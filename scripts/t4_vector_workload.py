"""Cosine similarities for a bounded set of caller-supplied unit vectors."""

import hashlib
import json
from math import fsum, isclose
from typing import Annotated

from pydantic import Field, model_validator

from model_pool_mcp.compute.contracts import (
    Alternative,
    Contract,
    Implementation,
    RoutingDecision,
    VectorMeasurement,
    Workload,
)

FIXTURE = "t4-vector-similarity-v1"
Component = Annotated[float, Field(strict=True, ge=-1, le=1, allow_inf_nan=False)]
Vector = Annotated[tuple[Component, ...], Field(min_length=2, max_length=64)]


class VectorBatch(Contract):
    vectors: Annotated[tuple[Vector, ...], Field(min_length=2, max_length=32)]

    @model_validator(mode="after")
    def check_shape_and_norm(self):
        width = len(self.vectors[0])
        for vector in self.vectors:
            if len(vector) != width or not isclose(
                fsum(x * x for x in vector), 1.0, abs_tol=1e-5
            ):
                raise ValueError("Vectors must have equal width and unit L2 norm")
        return self

    def payload(self):
        return json.dumps(self.vectors, separators=(",", ":"), allow_nan=False)


CUDA_CODE = """
from time import perf_counter
started = perf_counter()
import json
import torch
assert torch.cuda.is_available()
torch.set_float32_matmul_precision("highest")
x = torch.tensor(json.loads({payload!r}), device="cuda", dtype=torch.float32)
torch.cuda.synchronize()
start, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
start.record()
values = torch.mm(x, x.T)
end.record()
end.synchronize()
similarities = values.cpu().tolist()
print(json.dumps({{
    "hardware": torch.cuda.get_device_name(),
    "computation_ms": start.elapsed_time(end),
    "pipeline_ms": (perf_counter() - started) * 1000,
    "similarities": similarities,
}}))
"""


def input_digest(batch):
    return hashlib.sha256(batch.payload().encode()).hexdigest()


def prepare(batch):
    workload = Workload(
        capability="vector-similarity",
        workload_class=FIXTURE,
        size=len(batch.vectors),
        unit="items",
        precision="fp32",
        input_sha256=input_digest(batch),
    )
    expected = tuple(
        tuple(
            fsum(x * y for x, y in zip(left, right, strict=True))
            for right in batch.vectors
        )
        for left in batch.vectors
    )

    def decide(target):
        return RoutingDecision(
            alternatives=(
                Alternative(
                    implementation=Implementation(
                        implementation_id=FIXTURE,
                        capability=workload.capability,
                        engine="pytorch",
                        device_kind="gpu",
                        precision="fp32",
                    ),
                    target=target,
                ),
            ),
            selected_index=0,
            rationale="operator-approved-vector-similarity",
        )

    def measure(stdout, _assignment_ms):
        report = VectorMeasurement.model_validate_json(stdout)
        if len(report.similarities) != len(expected) or any(
            len(actual) != len(wanted)
            or any(not isclose(a, b, abs_tol=2e-6) for a, b in zip(actual, wanted))
            for actual, wanted in zip(report.similarities, expected)
        ):
            raise ValueError("GPU similarities disagree with the CPU reference")
        return report, report.pipeline_ms

    return workload, CUDA_CODE.format(payload=batch.payload()), decide, measure
