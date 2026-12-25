"""Assemble the reviewed E5 pilot and compare its summaries with the local CPU."""

import hashlib
import inspect
import json
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from model_pool_mcp.catalog import candidate, installed
from model_pool_mcp.compute.contracts import EmbeddingProbeMeasurement, Workload
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.provision import verify_artifacts
from scripts import e5_colab_bootstrap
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
    "scripts/e5_pilot_workload.py": "deb71f628348acf3131ebe236825690ed0e491578494c39a0cd9d91f2a7e0195",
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


def fixture_source(*, bootstrap=False):
    payload = fixture_definitions() + (
        "\nprint(json.dumps(run_probe(fixture_texts(SIZE, REPETITIONS), "
        "CudaEngine, encode_passages, padded_embeddings, profiled_cuda_operations), allow_nan=False))\n"
    )
    if not bootstrap:
        return payload
    boot = Path(e5_colab_bootstrap.__file__).read_bytes()
    if hashlib.sha256(boot).hexdigest() != "3f9b1444441a3bdfa07b19fded6c552c9697814c0b9c6ba30b5a2b3040523647":
        raise ValueError("The reviewed E5 wheel bootstrap changed")
    pins = {
        "onnxruntime-gpu": RUNTIME_VERSION,
        "tokenizers": TOKENIZERS_VERSION,
        "numpy": NUMPY_VERSION,
    }
    return (
        boot.decode()
        + f"\nprint(json.dumps(bootstrap_result({payload!r}, {pins!r}, {FIXTURE_ID!r}), allow_nan=False))\n"
    )


def cpu_reference():
    started = perf_counter()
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
    reference = {
        "token_counts": sample["token_counts"],
        "fingerprints": fingerprints(sample["vectors"]),
    }
    return reference, {
        "fixture": FIXTURE_ID,
        "representation": REPRESENTATION,
        "input_sha256": input_digest(fixture_texts(SIZE, REPETITIONS)),
        "cpu_reference_sha256": reference_digest(reference),
        "runtime_version": sample["runtime_version"],
        "passages": SIZE,
        "token_counts": sample["token_counts"],
        "model_setup_ms": sample["model_setup_ms"],
        "embedding_ms": sample["request_ms"],
        "embeddings_per_second": SIZE / (sample["request_ms"] / 1000),
        "worker_wall_ms": sample["process_wall_ms"],
        "wall_ms": (perf_counter() - started) * 1000,
        "peak_process_rss_kib": sample["peak_process_rss_kib"],
    }


def local_reference():
    return cpu_reference()[0]


def reference_digest(reference):
    return hashlib.sha256(json.dumps(reference, sort_keys=True).encode()).hexdigest()


class E5ProbeFailure(ValueError):
    """A known worker failure without provider stdout or credentials."""


def measure_fixture(stdout, reference):
    observed = json.loads(stdout)
    failure = observed.get("failure")
    if (
        observed.get("fixture") == FIXTURE_ID
        and isinstance(failure, str)
        and failure in e5_colab_bootstrap.BOOTSTRAP_FAILURES
    ):
        raise E5ProbeFailure(failure)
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
        cpu_reference_sha256=reference_digest(reference),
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
        bootstrap_ms=observed.get("bootstrap_ms", 0),
        memory=observed.get("memory"),
    )
    return measured, measured.pipeline_ms
