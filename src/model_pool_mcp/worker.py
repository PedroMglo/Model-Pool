"""Isolated subprocess: OS releases model memory when it exits."""
import json
from contextlib import redirect_stdout
import resource
import sys
import traceback
from pathlib import Path
from .contracts import PoolError
from .code_analysis import inspect_python

def main():
    diagnostics = False
    try:
        job = json.load(sys.stdin)
        diagnostics = job.get("diagnostics") is True
        with redirect_stdout(sys.stderr):
            if job["capability"] == "inspect_python":
                result = inspect_python(job["inputs"]["code"])
            elif job.get("engine") == "builtin":
                from .extended import builtins
                result = builtins(job["capability"], job["inputs"])
            elif job.get("engine") != "onnx-cpu":
                from .extended import specialized
                result = specialized(job)
            else:
                from .onnx_adapter import Engine
                result = Engine(Path(job["directory"]), job["threads"], job["artifacts"]).run(
                    job["capability"], job["inputs"], job["language"])
        print(json.dumps({"result": result, "peak_worker_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}, allow_nan=False))
    except PoolError as exc:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(json.dumps({"error": {"code": exc.code, "message": str(exc)}}))
    except ImportError:
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(json.dumps({"error": {"code": "dependency_missing", "message": "Install the relevant optional dependencies with repository setup"}}))
    except Exception as exc:
        # Do not expose user inputs or paths in tool responses. Only the
        # explicitly enabled local admin CLI can receive the worker traceback.
        if diagnostics:
            traceback.print_exc(file=sys.stderr)
        print(json.dumps({"error": {"code": "inference_failure", "message": type(exc).__name__}}))

if __name__ == "__main__":
    main()
