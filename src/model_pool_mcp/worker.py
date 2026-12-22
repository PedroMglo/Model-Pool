"""Isolated subprocess: OS releases model memory when it exits."""

import json
import resource
import sys
import time
import traceback
from contextlib import redirect_stdout
from pathlib import Path

from .code_analysis import inspect_python
from .contracts import PoolError


def main():
    diagnostics = False
    try:
        job = json.load(sys.stdin)
        diagnostics = job.get("diagnostics") is True
        start = time.monotonic()
        with redirect_stdout(sys.stderr):
            if job["capability"] == "inspect_python":
                result = inspect_python(job["inputs"]["code"])
            elif job["capability"] == "read_page":
                from .pdf_page import read_page

                result = read_page(job)
            elif job["capability"] == "analyze_video" or job.get("engine") == "vision-onnx-cpu":
                from .media import analyze

                result = analyze(job)
            elif job.get("engine") == "builtin":
                from .extended import builtins

                result = builtins(job["capability"], job["inputs"])
            elif job.get("engine") != "onnx-cpu":
                from .extended import specialized

                result = specialized(job)
            else:
                from .onnx_adapter import Engine

                model = Engine(Path(job["directory"]), job["threads"], job["artifacts"])
                job["loaded"] = time.monotonic()
                result = model.run(job["capability"], job["inputs"], job["language"])
        end = time.monotonic()
        loaded = job.get("loaded")
        timings = {
            "provider_ms": round((end - start) * 1000),
            "load_ms": round((loaded - start) * 1000) if loaded else None,
            "inference_ms": round((end - loaded) * 1000) if loaded else None,
        }
        print(
            json.dumps(
                {
                    "result": result,
                    "timings": timings,
                    "peak_worker_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                },
                allow_nan=False,
            )
        )
    except PoolError as exc:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(json.dumps({"error": {"code": exc.code, "message": str(exc)}}))
    except ImportError:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(
            json.dumps(
                {
                    "error": {
                        "code": "dependency_missing",
                        "message": "Install the relevant optional dependencies with repository setup",
                    }
                }
            )
        )
    except Exception as exc:
        # Do not expose user inputs or paths in tool responses. Only the
        # explicitly enabled local admin CLI can receive the worker traceback.
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(json.dumps({"error": {"code": "inference_failure", "message": type(exc).__name__}}))


if __name__ == "__main__":
    main()
