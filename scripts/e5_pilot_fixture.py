"""Assemble the reviewed E5 pilot and compare its summaries with the local CPU."""

import hashlib
import inspect
import json
from importlib.metadata import version
from pathlib import Path

from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.compute.contracts import EmbeddingProbeMeasurement, Workload
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.provision import verify_artifacts
from scripts.e5_cuda_study import _sample
from scripts.e5_inputs import fixture_texts
from scripts.e5_pilot_workload import (
    ARTIFACTS,
    BUCKET_SCALE,
    DIMENSION,
    FIXTURE_ID,
    MODEL_REVISION,
    MODEL_SOURCE,
    NUMPY_VERSION,
    OFFSETS,
    REPETITIONS,
    REPRESENTATION,
    ROLE,
    RUNTIME_VERSION,
    SIZE,
    TOKENIZERS_VERSION,
    fingerprints,
    input_digest,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "src/model_pool_mcp/onnx_adapter.py": "713776f289d55652c1e3d1f3e749ef87f6c745fb9047d96768cf298b6b528c44",
    "src/model_pool_mcp/onnx_cuda.py": "40d73be3d6320c873884a7a40b2a5e2ea9cced4436a03c6e4e3ed66f28eb50ed",
    "scripts/e5_inputs.py": "f656ed9fdd3dc7ac9f820432519e3b6e01cf6d00a5933e42e5718bc3fd32e1ca",
    "scripts/e5_pilot_workload.py": "965039a586a4fd0c6decb3061af3ae0c397c48bdbb3cafe926699854b4f0de8b",
}
WORKLOAD = Workload(
    capability="embed",
    workload_class="e5-near-limit-passages",
    size=SIZE,
    unit="items",
    visibility="synthetic",
    semantics="e5-masked-mean-l2-v1",
    precision="fp32",
    representation="onnx-fp32-e5-mean-l2-v1",
)


def fixture_definitions():
    error_source = inspect.getsource(PoolError)
    if hashlib.sha256(error_source.encode()).hexdigest() != (
        "41bf6b8efa5bb7a90ee7a78039c3e16bfe837d0e5a581d89f7d65f0e9a57a330"
    ):
        raise ValueError("The reviewed E5 fixture error contract changed")
    parts = [error_source]
    for path, digest in SOURCES.items():
        raw = (ROOT / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"The reviewed E5 fixture component changed: {path}")
        source = raw.decode("utf-8")
        if path.startswith("src/"):
            source = source.replace("from .contracts import PoolError\n", "")
            source = source.replace("from .onnx_adapter import Engine\n", "")
        parts.append(source)
    return "\n\n".join(parts)


def fixture_source():
    return fixture_definitions() + (
        "\nprint(json.dumps(run_probe(fixture_texts(SIZE, REPETITIONS), "
        "CudaEngine, encode_passages, padded_embeddings, profiled_cuda_operations), allow_nan=False))\n"
    )


def local_reference():
    model = candidate("e5-small")
    record = installed(model)
    if (
        model["source"] != MODEL_SOURCE
        or not record
        or record["revision"] != MODEL_REVISION
        or record["sha256"] != {name: digest for name, (_, digest) in ARTIFACTS.items()}
        or verify_artifacts("e5-small")["status"] != "ok"
        or version("tokenizers") != TOKENIZERS_VERSION
        or version("numpy") != NUMPY_VERSION
    ):
        raise ValueError(
            "The reviewed E5 CPU snapshot or package versions are unavailable"
        )
    sample = _sample("cpu", SIZE, ROLE, repetitions=REPETITIONS)
    if (
        sample["runtime_version"] != RUNTIME_VERSION
        or sample["dimension"] != DIMENSION
        or sample["role"] != ROLE
        or sample["pooling"] != "masked_mean_l2"
    ):
        raise ValueError("CPU results do not have the reviewed E5 representation")
    return {
        "token_counts": sample["token_counts"],
        "fingerprints": fingerprints(sample["vectors"]),
    }


def measure_fixture(stdout, reference):
    observed = json.loads(stdout)
    if (
        observed["fixture"] != FIXTURE_ID
        or observed["revision"] != MODEL_REVISION
        or observed["representation"] != REPRESENTATION
        or observed["input_sha256"] != input_digest(fixture_texts(SIZE, REPETITIONS))
        or observed["role"] != ROLE
        or observed["dimension"] != DIMENSION
        or observed["token_counts"] != reference["token_counts"]
        or observed["hardware"] not in ("Tesla T4", "NVIDIA T4")
        or observed["runtime_version"] != RUNTIME_VERSION
        or observed["tokenizers_version"] != TOKENIZERS_VERSION
        or observed["numpy_version"] != NUMPY_VERSION
        or not any(
            term in name.lower()
            for name in observed["cuda_operators"]
            for term in ("matmul", "gemm", "attention")
        )
    ):
        raise ValueError("The provider result does not match the reviewed E5 fixture")
    comparable = observed["fingerprints"]
    expected = reference["fingerprints"]
    if (
        len(comparable) != SIZE
        or len(expected) != SIZE
        or not all(
            len(result) == len(baseline) == len(OFFSETS)
            and any(
                remote == local for remote, local in zip(result, baseline, strict=True)
            )
            for result, baseline in zip(comparable, expected, strict=True)
        )
    ):
        raise ValueError("The provider E5 embeddings did not pass CPU parity")
    measured = EmbeddingProbeMeasurement(
        fixture_id=FIXTURE_ID,
        revision=MODEL_REVISION,
        representation=REPRESENTATION,
        input_sha256=observed["input_sha256"],
        cpu_reference_sha256=hashlib.sha256(
            json.dumps(reference, sort_keys=True).encode()
        ).hexdigest(),
        runtime_version=observed["runtime_version"],
        tokenizers_version=observed["tokenizers_version"],
        numpy_version=observed["numpy_version"],
        dimension=observed["dimension"],
        token_counts=observed["token_counts"],
        parity_bin_width=1 / BUCKET_SCALE,
        dependency_ms=observed["dependency_ms"],
        artifact_ms=observed["artifact_ms"],
        setup_ms=observed["setup_ms"],
        embedding_ms=observed["embedding_ms"],
        pipeline_ms=observed["pipeline_ms"],
    )
    return measured, measured.pipeline_ms
