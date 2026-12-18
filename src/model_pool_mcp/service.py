import fcntl
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
import psutil
from .catalog import catalog, installed, root, status
from .contracts import PoolError, Request
from .planner import plan

def get_int(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        if not low <= value <= high:
            raise ValueError()
        return value
    except ValueError:
        raise PoolError("invalid_config", f"Invalid {name}") from None

@contextmanager
def execution_slot():
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    with (base / "execution.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PoolError("busy", "Another operation is using this model pool; retry later") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)

def resolve(capability: str, language: str) -> tuple[dict, dict]:
    matches = [model for model in catalog() if model["installable"] and capability in model["capabilities"]
               and language in model["languages"]]
    if not matches:
        raise PoolError("not_supported", f"No implemented provider for {capability}")
    budget = get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 2500, 256, 65536)
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    available = psutil.virtual_memory().available // 1048576
    ready = [(model, installed(model)) for model in matches]
    if not any(record for _, record in ready):
        raise PoolError("model_unavailable", f"Install catalog provider for {capability} using the admin CLI")
    for model, record in ready:
        estimate = model["estimated_peak_mib"]
        if record and estimate is not None and estimate <= budget and available >= estimate + reserve:
            return model, record
    raise PoolError("resource_budget", "Estimated memory admission failed; no qualified fallback")

def discover() -> dict:
    return {"schema_version": 1, "models": status(),
            "builtins": ["inspect_python"], "transport": "stdio",
            "policy": "experimental; CPU only; one worker per call; no automatic downloads"}

def execute(req: Request) -> dict:
    try:
        steps = plan(req)
        results = []
        with execution_slot():
            for capability in steps:
                started = time.monotonic()
                job = {"capability": capability, "inputs": req.inputs.model_dump(), "language": req.language,
                       "threads": get_int("MODEL_POOL_THREADS", 2, 1, 16)}
                if capability == "inspect_python":
                    provenance = {"engine": "python-ast", "revision": sys.version.split()[0]}
                else:
                    model, lock = resolve(capability, req.language)
                    job["directory"] = str(root() / "models" / model["id"] / "snapshot")
                    job["artifacts"] = {name.rsplit("/", 1)[-1]: name for name in model["files"]}
                    provenance = {"model": model["id"], "source": model["source"], "engine": model["engine"],
                                  "revision": lock["revision"], "qualification": "experimental"}
                try:
                    response = subprocess.run([sys.executable, "-m", "model_pool_mcp.worker"],
                        input=json.dumps(job), capture_output=True, text=True, check=False,
                        timeout=get_int("MODEL_POOL_TIMEOUT_SECONDS", 60, 1, 600),
                        env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                             "CUDA_VISIBLE_DEVICES": ""})
                except subprocess.TimeoutExpired:
                    raise PoolError("timeout", f"{capability} worker timed out") from None
                if response.returncode:
                    raise PoolError("worker_failure", f"{capability} worker exited with code {response.returncode}")
                try:
                    payload = json.loads(response.stdout)
                except ValueError:
                    raise PoolError("worker_failure", "Invalid worker output") from None
                if "error" in payload:
                    raise PoolError(payload["error"]["code"], payload["error"]["message"])
                result = payload["result"]
                if capability == "embed":
                    result["representation_id"] = f'{provenance["source"]}@{provenance["revision"]}:onnx-fp32:e5-mean-l2-v1'
                results.append({"capability": capability, "provenance": provenance,
                                "elapsed_ms": round((time.monotonic() - started) * 1000),
                                "peak_worker_rss_kib": payload.get("peak_worker_rss_kib"), "result": result})
        return {"schema_version": 1, "status": "ok", "operations": results}
    except PoolError as exc:
        return {"schema_version": 1, "status": "error", "error": {"code": exc.code, "message": str(exc)}}
