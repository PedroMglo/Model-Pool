"""Isolated subprocess: OS releases model memory when it exits."""
import json
import resource
import sys
from pathlib import Path
from .contracts import PoolError
from .code_analysis import inspect_python

def main():
    try:
        job = json.load(sys.stdin)
        if job["capability"] == "inspect_python":
            result = inspect_python(job["inputs"]["code"])
        else:
            from .onnx_adapter import Engine
            result = Engine(Path(job["directory"]), job["threads"], job["artifacts"]).run(
                job["capability"], job["inputs"], job["language"])
        print(json.dumps({"result": result, "peak_worker_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}, allow_nan=False))
    except PoolError as exc:
        print(json.dumps({"error": {"code": exc.code, "message": str(exc)}}))
    except ImportError:
        print(json.dumps({"error": {"code": "dependency_missing", "message": "Install the [onnx] extra"}}))
    except Exception as exc:
        # Do not expose user inputs or paths in errors.
        print(json.dumps({"error": {"code": "inference_failure", "message": type(exc).__name__}}))

if __name__ == "__main__":
    main()
