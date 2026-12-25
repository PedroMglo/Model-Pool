"""Portable workload for a reviewed E5 pilot on fixed, public inputs."""

import hashlib
import json
import resource
import subprocess
import urllib.request
from ctypes import CDLL, RTLD_GLOBAL
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import urlsplit

MODEL_SOURCE = "intfloat/multilingual-e5-small"
MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
REPRESENTATION = MODEL_SOURCE + "@" + MODEL_REVISION + ":onnx-fp32:e5-mean-l2-v1"
FIXTURE_ID = "e5-near-limit-passages-v1"
SIZE = 16
REPETITIONS = 11
ROLE = "passage"
THREADS = 2
DIMENSION = 384
RUNTIME_VERSION = "1.32.0"
TOKENIZERS_VERSION = "0.22.2"
NUMPY_VERSION = "2.5.5"
BUCKET_SCALE = 16384
OFFSETS = (0, 0.25, 0.5, 0.75)
ARTIFACTS = {
    "onnx/model.onnx": (
        470268510,
        "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665",
    ),
    "onnx/config.json": (
        653,
        "bbb7c1333fc4b3e27fbc9cd5d2070aabcc1d4dfb99917c3633e772f97545a6b6",
    ),
    "onnx/tokenizer.json": (
        17082730,
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
}


def input_digest(texts):
    payload = json.dumps([ROLE, *texts], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def fingerprints(vectors):
    import numpy as np

    ordered = np.asarray(vectors, dtype=np.float64)
    if ordered.shape != (SIZE, DIMENSION) or not np.isfinite(ordered).all():
        raise ValueError("Invalid fixture embedding shape or values")
    if not np.allclose(np.linalg.norm(ordered, axis=1), 1, atol=1e-6, rtol=0):
        raise ValueError("Fixture embeddings are not normalized")
    scaled = ordered * BUCKET_SCALE
    return [
        [
            hashlib.sha256(np.floor(row + offset).astype("<i4").tobytes()).hexdigest()
            for offset in OFFSETS
        ]
        for row in scaled
    ]


class PublicModelRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = urlsplit(newurl)
        host = destination.hostname or ""
        if destination.scheme != "https" or not (
            host == "huggingface.co" or host.endswith((".huggingface.co", ".hf.co"))
        ):
            raise ValueError(
                "Public artifact redirect is outside the Hugging Face hosts"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_snapshot(directory):
    opener = urllib.request.build_opener(PublicModelRedirect())
    base = f"https://huggingface.co/{MODEL_SOURCE}/resolve/{MODEL_REVISION}/"
    for name, (expected_bytes, expected_digest) in ARTIFACTS.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        checksum = hashlib.sha256()
        observed_bytes = 0
        with opener.open(base + name, timeout=20) as response, path.open("xb") as file:
            while chunk := response.read(1024 * 1024):
                observed_bytes += len(chunk)
                if observed_bytes > expected_bytes:
                    raise ValueError("Public model artifact exceeds its recorded size")
                checksum.update(chunk)
                file.write(chunk)
        if observed_bytes != expected_bytes or checksum.hexdigest() != expected_digest:
            raise ValueError(
                "Public model artifact does not match the reviewed snapshot"
            )
    return directory


def t4_hardware():
    result = subprocess.run(
        ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    (hardware,) = result.stdout.splitlines()
    if hardware not in ("Tesla T4", "NVIDIA T4"):
        raise ValueError("The reviewed E5 pilot requires exactly one T4")
    return hardware


def check_cuda_libraries(runtime):
    """Check that the compiled provider can load its native dependencies."""
    libraries = Path(runtime.__file__).resolve().parent / "capi"
    try:
        CDLL(str(libraries / "libonnxruntime_providers_shared.so"), mode=RTLD_GLOBAL)
        CDLL(str(libraries / "libonnxruntime_providers_cuda.so"))
    except OSError:
        raise ValueError(
            "The reviewed ONNX Runtime CUDA libraries cannot load"
        ) from None


def t4_memory():
    observed = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        capture_output=True,
        check=True,
        timeout=5,
    )
    (row,) = observed.stdout.splitlines()
    used, total = map(int, row.split(","))
    if not 0 <= used <= total or total <= 0:
        raise ValueError("Invalid T4 memory observation")
    return used, total


def run_probe(
    texts,
    engine_factory,
    encode,
    inference,
    profile,
    *,
    acquire=download_snapshot,
    inspect_device=t4_hardware,
):
    started = perf_counter()
    import numpy
    import onnxruntime
    import tokenizers

    if (
        onnxruntime.__version__ != RUNTIME_VERSION
        or tokenizers.__version__ != TOKENIZERS_VERSION
        or numpy.__version__ != NUMPY_VERSION
        or "CUDAExecutionProvider" not in onnxruntime.get_available_providers()
    ):
        raise ValueError("The runtime lacks the reviewed E5 CUDA dependencies")
    check_cuda_libraries(onnxruntime)
    hardware = inspect_device()
    before_mib, total_mib = t4_memory()
    dependency_ms = (perf_counter() - started) * 1000
    artifacts = {Path(name).name: name for name in ARTIFACTS}
    with TemporaryDirectory(prefix="model-pool-e5-pilot-") as name:
        work = Path(name)
        phase = perf_counter()
        snapshot = acquire(work)
        artifact_ms = (perf_counter() - phase) * 1000
        phase = perf_counter()
        engine = engine_factory(
            snapshot, THREADS, artifacts, profile_prefix=work / "e5"
        )
        setup_ms = (perf_counter() - phase) * 1000
        setup_mib, setup_total = t4_memory()
        phase = perf_counter()
        tokens = encode(engine.tokenizer, texts, ROLE)
        result = inference(engine, tokens, ROLE)
        embedding_ms = (perf_counter() - phase) * 1000
        result_mib, result_total = t4_memory()
        if total_mib != setup_total or total_mib != result_total:
            raise ValueError("T4 capacity changed during the fixture")
        cuda_operators = profile(engine.session)["CUDAExecutionProvider"]
        rows = fingerprints(result["vectors"])
    return {
        "fixture": FIXTURE_ID,
        "revision": MODEL_REVISION,
        "representation": REPRESENTATION,
        "input_sha256": input_digest(texts),
        "hardware": hardware,
        "role": ROLE,
        "dimension": DIMENSION,
        "token_counts": [len(row) for row in tokens["input_ids"]],
        "runtime_version": onnxruntime.__version__,
        "tokenizers_version": tokenizers.__version__,
        "numpy_version": numpy.__version__,
        "cuda_operators": cuda_operators,
        "fingerprints": rows,
        "dependency_ms": dependency_ms,
        "artifact_ms": artifact_ms,
        "setup_ms": setup_ms,
        "embedding_ms": embedding_ms,
        "pipeline_ms": (perf_counter() - started) * 1000,
        "memory": {
            "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "device_total_mib": total_mib,
            "device_used_mib": (before_mib, setup_mib, result_mib),
        },
    }
