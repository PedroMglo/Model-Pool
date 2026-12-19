"""Screen the installed, revision-pinned E5 model on local CPU and CUDA."""

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from model_pool_mcp.catalog import candidate, root
from model_pool_mcp.compute.capacity import percentile
from model_pool_mcp.compute.contracts import (
    EmbeddingShape,
    Target,
    TimingEstimate,
    Workload,
    utcnow,
)
from model_pool_mcp.compute.local import implementation, target
from model_pool_mcp.compute.local_cuda import CudaDevice, probe_cuda
from model_pool_mcp.compute.routing import Candidate
from model_pool_mcp.compute.shadow import (
    CudaQualification,
    ParityEvidence,
    ShadowEntry,
    ShadowSnapshot,
    _local_contract,
)
from model_pool_mcp.onnx_adapter import Engine
from model_pool_mcp.provision import verify_artifacts

MODEL_ID = "e5-small"
SIZES = (1, 4, 16)
THREADS = 2
CUDA = "CUDAExecutionProvider"
CPU = "CPUExecutionProvider"
TIMING_FIELDS = (
    "model_setup_ms",
    "request_ms",
    "process_wall_ms",
    "end_to_end_ms",
)
TEXTS = tuple(
    text
    for pt, en in (
        ("gestão de memória", "memory management"),
        ("planeamento de tarefas", "task scheduling"),
        ("monitorização de processos", "process monitoring"),
        ("validação de entradas", "input validation"),
        ("auditoria de custos", "cost accounting"),
        ("processamento numérico", "numerical processing"),
        ("análise de resultados", "result analysis"),
        ("recuperação de falhas", "failure recovery"),
    )
    for text in (
        (
            "O relatório técnico aborda " + pt + " em pedidos de computação. "
            "O estudo descreve os dados de entrada e compara os resultados repetidos. "
            "O operador regista também os recursos usados e os limites das medições."
        ),
        (
            "The technical report covers " + en + " for compute requests. "
            "The study describes the inputs and compares the repeated results. "
            "The operator also records resource use and the limits of the measurements."
        ),
    )
)


class CudaQualificationEngine(Engine):
    def __init__(self, directory, artifacts, profile_prefix):
        self.profile_prefix = profile_prefix
        super().__init__(directory, THREADS, artifacts)

    def _open_session(self, ort, model_path, options):
        if CUDA not in ort.get_available_providers():
            raise RuntimeError("CUDA execution provider is unavailable")
        if self.profile_prefix:
            options.enable_profiling = True
            options.profile_file_prefix = str(self.profile_prefix)
        session = ort.InferenceSession(
            str(model_path),
            sess_options=options,
            providers=[
                (CUDA, {"use_tf32": "0", "gpu_mem_limit": str(2 * 1024**3)}),
                CPU,
            ],
        )
        if session.get_providers()[0] != CUDA:
            raise RuntimeError("ONNX Runtime did not initialize CUDA")
        session.disable_fallback()
        return session


def _batched_embeddings(engine, texts, role):
    encodings = engine.tokenizer.encode_batch([f"{role}: {text}" for text in texts])
    width = max(len(row.ids) for row in encodings)
    if width > 512:
        raise ValueError("E5 fixture input exceeds the worker token limit")
    data = {"input_ids": [], "attention_mask": [], "token_type_ids": []}
    for row in encodings:
        missing = width - len(row.ids)
        data["input_ids"].append(row.ids + [engine.config["pad_token_id"]] * missing)
        data["attention_mask"].append(row.attention_mask + [0] * missing)
        data["token_type_ids"].append(row.type_ids + [0] * missing)
    hidden = engine._run_tokens(data, "last_hidden_state")
    if hidden.shape != (len(texts), width, 384):
        raise ValueError("Unexpected batched E5 output shape")
    vectors = [
        engine._embedding_vector(
            hidden[index : index + 1], engine.np.asarray(mask), 384
        )
        for index, mask in enumerate(data["attention_mask"])
    ]
    return {
        "vectors": vectors,
        "dimension": 384,
        "role": role,
        "pooling": "masked_mean_l2",
    }


def _fixture_texts(size, repetitions):
    return tuple(" ".join([text] * repetitions) for text in TEXTS[:size])


def _worker(backend, size, role, profile_prefix, batch, repetitions):
    import onnxruntime

    model = candidate(MODEL_ID)
    directory = root() / "models" / MODEL_ID / "snapshot"
    artifacts = {Path(name).name: name for name in model["files"]}
    texts = _fixture_texts(size, repetitions)
    started = perf_counter()
    engine = (
        CudaQualificationEngine(directory, artifacts, profile_prefix)
        if backend == "cuda"
        else Engine(directory, THREADS, artifacts)
    )
    model_setup_ms = (perf_counter() - started) * 1000
    started = perf_counter()
    result = (
        _batched_embeddings(engine, texts, role)
        if batch
        else engine.run(
            "embed", {"texts": texts, "embedding_role": role}, "multilingual"
        )
    )
    request_ms = (perf_counter() - started) * 1000
    provider_ops = {}
    if profile_prefix:
        trace = json.loads(Path(engine.session.end_profiling()).read_text())
        for event in trace:
            args = event.get("args", {})
            provider, operation = args.get("provider"), args.get("op_name")
            if event.get("cat") == "Node" and provider and operation:
                provider_ops.setdefault(provider, set()).add(operation)
        cuda_ops = provider_ops.get(CUDA, ())
        if not any(
            term in name.lower()
            for name in cuda_ops
            for term in ("matmul", "gemm", "attention")
        ):
            raise RuntimeError("No CUDA matrix or attention operator was observed")
    return {
        "runtime_version": onnxruntime.__version__,
        "model_setup_ms": model_setup_ms,
        "request_ms": request_ms,
        "dimension": result["dimension"],
        "role": result["role"],
        "pooling": result["pooling"],
        "vectors": result["vectors"],
        "provider_ops": {
            provider: sorted(ops) for provider, ops in provider_ops.items()
        },
    }


def _sample(backend, size, role, profile_prefix=None, *, batch=False, repetitions=1):
    sample_started = perf_counter()
    device_preflight_ms = None
    device = None
    if backend == "cuda":
        device = probe_cuda()
        if device.busy:
            raise RuntimeError("The GPU already has an active compute process")
        device_preflight_ms = (perf_counter() - sample_started) * 1000
    command = [
        sys.executable,
        "-m",
        "scripts.e5_cuda_study",
        "--worker",
        backend,
        "--size",
        str(size),
        "--role",
        role,
        "--text-repetitions",
        str(repetitions),
    ]
    if profile_prefix:
        command.extend(("--profile-prefix", str(profile_prefix)))
    if batch:
        command.append("--batch")
    started = perf_counter()
    proc = subprocess.run(
        command,
        check=False,
        env={**os.environ, "OMP_NUM_THREADS": str(THREADS)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode:
        raise RuntimeError(proc.stderr[-2000:] or f"{backend} worker failed")
    wall_ms = (perf_counter() - started) * 1000
    payload = json.loads(proc.stdout)
    return {
        **payload,
        "device": device,
        "device_preflight_ms": device_preflight_ms,
        "process_wall_ms": wall_ms,
        "end_to_end_ms": (perf_counter() - sample_started) * 1000,
    }


def _compare(cpu, gpu, size):
    import numpy as np

    expected = cpu["dimension"], cpu["role"], cpu["pooling"], cpu["runtime_version"]
    actual = gpu["dimension"], gpu["role"], gpu["pooling"], gpu["runtime_version"]
    if actual != expected or actual[0] != 384:
        raise ValueError("E5 output metadata or ONNX Runtime version diverged")
    left, right = np.asarray(cpu["vectors"]), np.asarray(gpu["vectors"])
    if left.shape != (size, 384) or right.shape != left.shape:
        raise ValueError("Unexpected embedding shape")
    norms = np.linalg.norm(left, axis=1), np.linalg.norm(right, axis=1)
    cosine = np.sum(left * right, axis=1) / (norms[0] * norms[1])
    max_error = float(np.max(np.abs(left - right)))
    min_cosine = float(np.min(cosine))
    if not np.allclose(norms, 1, atol=1e-6, rtol=0) or not (
        max_error <= 1e-4 and min_cosine >= 0.99999
    ):
        raise ValueError("E5 CUDA vector parity failed")
    return {"max_absolute_error": max_error, "min_cosine": min_cosine}


def shadow_snapshot(report):
    """Translate a paired study into the existing operator evidence format."""
    if (
        report["model"] != MODEL_ID
        or not report["padded_batch"]
        or report["cpu_padded_batch"]
    ):
        raise ValueError("Shadow evidence requires per-input E5 CPU and padded CUDA")
    (case,) = report["passages"]
    runs = case["samples"]
    if len(runs) < 20 or not all(
        0 <= row["max_absolute_error"] <= 1e-4
        and 0.99999 <= row["min_cosine"] <= 1.000001
        for row in [report["query_parity"], *runs]
    ):
        raise ValueError("Shadow evidence requires at least 20 parity-checked pairs")
    cpu = _local_contract(
        implementation("embed", "onnx-cpu", model=MODEL_ID, revision=report["revision"])
    )
    workload = Workload(
        capability="embed",
        workload_class="texts",
        size=case["size"],
        unit="items",
        semantics=cpu.semantics,
        precision=cpu.precision,
        representation=cpu.representation,
    )
    shape = EmbeddingShape(
        role="passage",
        token_counts=tuple(sorted(case["tokens_per_passage"])),
        runtime_version=report["runtime_version"],
        threads=report["threads"],
    )
    cpu_target = Target.model_validate(report["cpu_target"])
    device = CudaDevice.model_validate(report["device"])
    if cpu_target.external or cpu_target.device_kind != "cpu" or device.busy:
        raise ValueError(
            "Study targets must identify the local CPU and idle CUDA device"
        )

    def measured(backend):
        samples = [row[backend]["end_to_end_ms"] for row in runs]
        if not all(math.isfinite(value) and value > 0 for value in samples):
            raise ValueError("A paired sample needs a positive measured duration")
        return TimingEstimate(
            source="measured-history",
            p50_ms=percentile(samples, 0.50),
            p95_ms=percentile(samples, 0.95),
            samples=len(samples),
            observed_from=report["observed_from"],
            observed_until=report["observed_until"],
        )

    return ShadowSnapshot(
        workload=workload,
        language="multilingual",
        embedding_shape=shape,
        local_candidate=Candidate(
            implementation=cpu,
            target=cpu_target,
            qualified=True,
            estimate=measured("cpu"),
            estimate_workload=workload,
        ),
        alternatives=(
            ShadowEntry(
                candidate=Candidate(
                    implementation=cpu.model_copy(
                        update={
                            "implementation_id": "e5-small.embed.cuda-padded",
                            "engine": "onnx-cuda",
                            "device_kind": "gpu",
                        }
                    ),
                    target=device.target,
                    qualified=True,
                    estimate=measured("cuda"),
                    estimate_workload=workload,
                ),
                parity=ParityEvidence(
                    fixture="e5-cuda-padded",
                    observed_at=report["observed_until"],
                    local_implementation=cpu,
                    embedding_dimension=384,
                    masked_mean_l2_verified=True,
                    matching_vectors=True,
                ),
                cuda=CudaQualification(
                    driver_version=device.driver_version,
                    observed_free_mib=min(row["cuda_free_mib"] for row in runs),
                ),
            ),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, choices=(1, 3, 5, 20), default=3)
    parser.add_argument(
        "--batch", action="store_true", help="Screen a single padded ONNX batch"
    )
    parser.add_argument(
        "--cpu-per-input",
        action="store_true",
        help="Compare the ordinary per-input CPU worker with padded CUDA",
    )
    parser.add_argument("--worker", choices=("cpu", "cuda"), help=argparse.SUPPRESS)
    parser.add_argument(
        "--size", type=int, choices=SIZES, help="Restrict the study to one batch size"
    )
    length = parser.add_mutually_exclusive_group()
    length.add_argument(
        "--text-repetitions",
        type=int,
        choices=(1, 6, 11),
        default=1,
        help="Select the short, medium or near-limit passage fixture",
    )
    length.add_argument(
        "--long",
        action="store_const",
        const=6,
        dest="text_repetitions",
        help="Use the same medium-length fixture as the original screen",
    )
    parser.add_argument(
        "--role",
        choices=("passage", "query"),
        default="passage",
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--profile-prefix", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--shadow-report",
        type=Path,
        help="Convert one paired E5 study to shadow evidence",
    )
    args = parser.parse_args()
    if args.shadow_report:
        snapshot = shadow_snapshot(json.loads(args.shadow_report.read_text()))
        print(json.dumps([snapshot.model_dump(mode="json")], indent=2))
        return
    if args.cpu_per_input and not args.batch:
        parser.error("--cpu-per-input requires --batch")
    if args.worker:
        print(
            json.dumps(
                _worker(
                    args.worker,
                    args.size or 16,
                    args.role,
                    args.profile_prefix,
                    args.batch,
                    args.text_repetitions,
                )
            )
        )
        return
    observed_from = utcnow()
    verified = verify_artifacts(MODEL_ID)
    if verified["status"] != "ok":
        raise ValueError("E5 artifact hashes failed verification")

    from tokenizers import Tokenizer

    tokenizer_file = next(
        name
        for name in candidate(MODEL_ID)["files"]
        if Path(name).name == "tokenizer.json"
    )
    tokenizer = Tokenizer.from_file(
        str(root() / "models" / MODEL_ID / "snapshot" / tokenizer_file)
    )
    token_counts = [
        len(row.ids)
        for row in tokenizer.encode_batch(
            [
                f"passage: {text}"
                for text in _fixture_texts(max(SIZES), args.text_repetitions)
            ]
        )
    ]
    if max(token_counts) > 512:
        raise ValueError("E5 passage fixture exceeds the worker token limit")

    with TemporaryDirectory(prefix="model-pool-ort-profile-") as directory:
        proof = _sample(
            "cuda",
            4,
            "query",
            Path(directory) / "e5",
            batch=args.batch,
            repetitions=args.text_repetitions,
        )
    result = {
        "model": MODEL_ID,
        "revision": verified["revision"],
        "runtime_version": proof["runtime_version"],
        "padded_batch": args.batch,
        "cpu_padded_batch": args.batch and not args.cpu_per_input,
        "cpu_target": target().model_dump(mode="json"),
        "threads": THREADS,
        "observed_from": observed_from.isoformat(),
        "long_inputs": args.text_repetitions > 1,
        "text_repetitions": args.text_repetitions,
        "query_parity": _compare(
            _sample("cpu", 4, "query", repetitions=args.text_repetitions), proof, 4
        ),
        "profile_ops_by_provider": proof["provider_ops"],
        "device": proof["device"].model_dump(mode="json"),
        "passages": [],
    }
    for size in (args.size,) if args.size else SIZES:
        reference = (
            _sample("cpu", size, "passage", repetitions=args.text_repetitions)
            if args.batch
            else None
        )
        runs = []
        for index in range(args.repeat):
            backends = ("cpu", "cuda") if index % 2 == 0 else ("cuda", "cpu")
            pair = {
                backend: _sample(
                    backend,
                    size,
                    "passage",
                    batch=args.batch and (backend == "cuda" or not args.cpu_per_input),
                    repetitions=args.text_repetitions,
                )
                for backend in backends
            }
            parity = _compare(pair["cpu"], pair["cuda"], size)
            device = pair["cuda"]["device"]
            if (device.hardware, device.driver_version) != (
                proof["device"].hardware,
                proof["device"].driver_version,
            ):
                raise ValueError("CUDA hardware or driver changed during the study")
            if reference is not None:
                _compare(reference, pair["cpu"], size)
                _compare(reference, pair["cuda"], size)
            runs.append(
                {
                    **parity,
                    "cuda_free_mib": device.free_mib,
                    **{
                        backend: {
                            key: pair[backend][key]
                            for key in (*TIMING_FIELDS, "device_preflight_ms")
                        }
                        for backend in backends
                    },
                }
            )
        summary = {
            backend: {
                key: statistics.median(row[backend][key] for row in runs)
                for key in TIMING_FIELDS
            }
            for backend in ("cpu", "cuda")
        }
        summary["cuda"]["device_preflight_ms"] = statistics.median(
            row["cuda"]["device_preflight_ms"] for row in runs
        )
        result["passages"].append(
            {
                "size": size,
                "tokens_per_passage": token_counts[:size],
                "medians_ms": summary,
                "p95_process_wall_ms": {
                    backend: percentile(
                        [row[backend]["process_wall_ms"] for row in runs], 0.95
                    )
                    for backend in ("cpu", "cuda")
                }
                if len(runs) >= 20
                else None,
                "p95_end_to_end_ms": {
                    backend: percentile(
                        [row[backend]["end_to_end_ms"] for row in runs], 0.95
                    )
                    for backend in ("cpu", "cuda")
                }
                if len(runs) >= 20
                else None,
                "samples": runs,
            }
        )
    result["observed_until"] = utcnow().isoformat()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
