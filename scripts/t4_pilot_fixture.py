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


SIZES = {"small": (2048, 512), "medium": (8192, 2048), "large": (32768, 8192)}


def workload_for(size):
    if size is None:
        return WORKLOAD
    return WORKLOAD.model_copy(
        update={"size": sum(SIZES[size]), "workload_class": "t4-benchmark-" + size}
    )


def fixture_source(size=None, *, cpu=False):
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError("The reviewed notebook changed")
    (cell,) = [cell for cell in json.loads(raw)["cells"] if cell["cell_type"] == "code"]
    profile = "cpu-reference" if cpu else "colab-t4"
    source = "".join(cell["source"]).replace(
        'PROFILE = "kaggle-t4-x2"', f'PROFILE = "{profile}"', 1
    )
    if size is None:
        return source
    train, test = SIZES[size]
    return (
        source.replace("import json", "import hashlib\nimport json", 1)
        .replace("2048, 512, 16, 40", f"{train}, {test}, 16, 40", 1)
        .replace(
            "    x, y = samples.to(device), labels.to(device)",
            """    prepared = perf_counter()
    x, y = samples.to(device), labels.to(device)
    if on_gpu:
        torch.cuda.synchronize(device)
    transferred = perf_counter()""",
            1,
        )
        .replace(
            "accuracy_tensor = (model(x[TRAIN_SIZE:]).argmax(dim=1) == y[TRAIN_SIZE:]).float().mean()",
            "predictions = model(x[TRAIN_SIZE:]).argmax(dim=1)\n"
            "        accuracy_tensor = (predictions == y[TRAIN_SIZE:]).float().mean()",
            1,
        )
        .replace(
            "    accuracy = accuracy_tensor.item()",
            """    transfer_output = perf_counter()
    accuracy = accuracy_tensor.item()
    prediction_bytes = predictions.cpu().numpy().astype("uint8").tobytes()
    transfer_end = perf_counter()
    digest = hashlib.sha256(prediction_bytes).hexdigest()
    data_digest = hashlib.sha256(samples.numpy().tobytes() + labels.numpy().astype("uint8").tobytes()).hexdigest()""",
            1,
        )
        .replace(
            '"setup_wall_seconds": computing - started,',
            '"setup_wall_seconds": prepared - started + computing - transferred,\n'
            '            "transfer_wall_seconds": (transferred - prepared) + (transfer_end - transfer_output),\n'
            '            "prediction_digest": digest, "data_digest": data_digest,',
            1,
        )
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


def measure_fixture(stdout, confirmation_source, assignment_ms, size=None):
    report = json.loads(stdout)
    (row,) = report["results"]
    if (
        report["fixture"] != IMPLEMENTATION
        or report["profile"] != "colab-t4"
        or report["data"] != "synthetic"
        or (report["train_samples"], report["test_samples"])
        != (SIZES[size] if size else (2048, 512))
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
        benchmark_size=size,
        prediction_digest=row["prediction_digest"] if size else None,
        data_digest=row["data_digest"] if size else None,
        transfer_ms=row["transfer_wall_seconds"] * 1000 if size else None,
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
