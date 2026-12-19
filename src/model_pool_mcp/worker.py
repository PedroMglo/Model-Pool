"""Isolated subprocess: OS releases model memory when it exits."""
import json
from contextlib import redirect_stdout
import resource
import sys
import traceback
from time import monotonic
from pathlib import Path
from .contracts import PoolError
from .code_analysis import inspect_python

def _respond(payload, started):
    usage = resource.getrusage(resource.RUSAGE_SELF)
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({**payload, "peak_worker_rss_kib": usage.ru_maxrss,
                      "cpu_core_seconds": usage.ru_utime + usage.ru_stime + children.ru_utime + children.ru_stime,
                      "worker_pipeline_ms": (monotonic() - started) * 1000 if started is not None else None},
                     allow_nan=False))


def main():
    diagnostics = False
    started = None
    try:
        job = json.load(sys.stdin)
        diagnostics = job.get("diagnostics") is True
        token_counts = [] if job.get("embedding_shape") is True else None
        cuda_timings = {}
        started = monotonic()
        with redirect_stdout(sys.stderr):
            if job["capability"] == "inspect_python":
                result = inspect_python(job["inputs"]["code"])
            elif job.get("engine") == "builtin":
                from .extended import builtins
                result = builtins(job["capability"], job["inputs"])
            elif job.get("engine") != "onnx-cpu":
                from .extended import specialized
                result = specialized(job)
            elif job.get("cuda_shape") is not None:
                from onnxruntime import __version__
                from .compute.contracts import EmbeddingShape
                from .onnx_cuda import CudaEngine, padded_embeddings

                approved = EmbeddingShape.model_validate(job["cuda_shape"])
                role = job["inputs"]["embedding_role"]
                if (job["capability"] != "embed" or approved.role != role
                        or approved.runtime_version != __version__ or approved.threads != job["threads"]):
                    raise PoolError("cuda_shape_mismatch", "CUDA request differs from the qualified profile")
                tokens = job["cuda_tokens"]
                if tuple(sorted(len(row) for row in tokens["input_ids"])) != approved.token_counts:
                    raise PoolError("cuda_shape_mismatch", "CUDA token profile changed before inference")
                setup_at = monotonic()
                engine = CudaEngine(Path(job["directory"]), job["threads"], job["artifacts"], tokenize=False)
                cuda_timings["local_cuda_setup_ms"] = (monotonic() - setup_at) * 1000
                run_at = monotonic()
                result = padded_embeddings(engine, tokens, role)
                cuda_timings["local_cuda_embedding_ms"] = (monotonic() - run_at) * 1000
            else:
                from .onnx_adapter import Engine
                result = Engine(Path(job["directory"]), job["threads"], job["artifacts"]).run(
                    job["capability"], job["inputs"], job["language"], token_counts=token_counts)
        payload = {"result": result, **cuda_timings}
        if token_counts:
            from onnxruntime import __version__
            payload["embedding_shape"] = {
                "role": result["role"],
                "token_counts": sorted(token_counts),
                "runtime_version": __version__,
                "threads": job["threads"],
            }
        _respond(payload, started)
    except PoolError as exc:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        _respond({"error": {"code": exc.code, "message": str(exc)}}, started)
    except ImportError:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        _respond({"error": {"code": "dependency_missing", "message": "Install the relevant optional dependencies with repository setup"}}, started)
    except Exception as exc:
        # Do not expose user inputs or paths in tool responses. Only the
        # explicitly enabled local admin CLI can receive the worker traceback.
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        _respond({"error": {"code": "inference_failure", "message": type(exc).__name__}}, started)

if __name__ == "__main__":
    main()
