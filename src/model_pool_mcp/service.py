import fcntl
import json
import os
import subprocess
import shutil
import signal
from importlib.util import find_spec
import sys
import time
from contextlib import contextmanager
from uuid import uuid4
import psutil
from .catalog import catalog, installed, candidate, root, status
from .contracts import PoolError, Request
from .planner import plan
from .compute import local as compute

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
    path = base / "execution.lock"
    with path.open("r" if path.exists() else "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PoolError("busy", "Another operation is using this model pool; retry later") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)

def resolve(capability: str, language: str, *, trace=None) -> tuple[dict, dict]:
    matches = [model for model in catalog() if model["installable"] and capability in model["capabilities"]
               and language in model["languages"]]
    if not matches:
        raise PoolError("not_supported", f"No implemented provider for {capability}")
    budget = get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 6000, 256, 65536)
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    available = psutil.virtual_memory().available // 1048576
    ready = [(model, installed(model) if all(installed(candidate(dep)) for dep in model.get("requires", []))
              else None) for model in matches]
    alternatives = []
    for model, record in ready:
        estimate = model["estimated_peak_mib"]
        if not record:
            reasons = ("artifacts-unavailable",)
        elif estimate is None or estimate > budget or available < estimate + reserve:
            reasons = ("host-memory-admission",)
        else:
            reasons = ()
        alternatives.append((compute.implementation(
            capability, model["engine"], model=model["id"], revision=record["revision"] if record else None,
        ), reasons))
    decision = compute.place(trace.receipt.workload if trace else compute.Workload(
        capability=capability, workload_class="resolve", size=0, unit="items"
    ), alternatives)
    if trace is not None:
        trace.update(persist=False, decision=decision)
    if decision.selected_index is not None:
        return ready[decision.selected_index]
    if not any(record for _, record in ready):
        raise PoolError("model_unavailable", f"Install catalog provider for {capability} using the admin CLI")
    raise PoolError("resource_budget", "Estimated memory admission failed; no qualified fallback")

BUILTINS = {"inspect_python":"python-ast","inspect_code":"tree-sitter/sqlglot",
            "solve_linear":"sympy","check_constraints":"z3","optimize_selection":"ortools",
            "forecast":"sklearn-linearregression","detect_anomalies":"sklearn-isolationforest"}

def discover() -> dict:
    packages = {"onnx":"onnxruntime","entities":"gliner","documents":"docling","audio":"faster_whisper",
                "code":"tree_sitter","sql":"sqlglot","math":"sympy","constraints":"z3","optimization":"ortools","ml":"sklearn"}
    return {"schema_version": 1, "models": status(),
            "builtins": list(BUILTINS), "storage_path": str(root()),
            "engine_dependencies": {**{k:find_spec(v) is not None for k,v in packages.items()},"tesseract":bool(shutil.which("tesseract"))},
            "transport": "stdio",
            "policy": "experimental; CPU only; one worker per call; no automatic downloads"}

def _run_worker(capability: str, req: Request, trace, *, diagnostics: bool = False) -> dict:
    started = time.monotonic()
    job = {"capability": capability, "inputs": req.inputs.model_dump(), "language": req.language,
           "threads": get_int("MODEL_POOL_THREADS", 2, 1, 16), "diagnostics": diagnostics}
    if capability in BUILTINS:
        job["engine"] = "builtin"
        implementation = compute.implementation(capability, BUILTINS[capability],
                                                revision=compute.builtin_revision(capability))
        trace.update(persist=False, decision=compute.place(trace.receipt.workload, [(implementation, ())]))
        provenance = {"engine": BUILTINS[capability], "revision": sys.version.split()[0]}
    else:
        try:
            model, lock = resolve(capability, req.language, trace=trace)
        except PoolError:
            compute.shadow(trace, req.language)
            raise
        job["directory"] = str((root() / "models" / model["id"] / "snapshot").resolve())
        job["engine"] = model["engine"]
        job["dependencies"] = {dep:str((root()/"models"/dep/"snapshot").resolve()) for dep in model.get("requires",[])}
        job["artifacts"] = {name.rsplit("/", 1)[-1]: name for name in model["files"]}
        if "onnx/model_quantized.onnx" in model["files"]:
            job["artifacts"]["model.onnx"] = "onnx/model_quantized.onnx"
        provenance = {"model": model["id"], "source": model["source"], "engine": model["engine"],
                      "revision": lock["revision"], "qualification": "experimental",
                      "dependencies": {dep:installed(candidate(dep))["revision"] for dep in model.get("requires",[])}}
    if capability == "embed" and provenance.get("model") == "e5-small":
        job["embedding_shape"] = os.getenv("MODEL_POOL_SHADOW_ROUTING") == "1"
    if not job.get("embedding_shape"):
        compute.shadow(trace, req.language)
    timeout = get_int("MODEL_POOL_TIMEOUT_SECONDS", 180 if capability in ("analyze_document","transcribe","extract_entities") else 60, 1, 600)
    env = {**os.environ,"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","CUDA_VISIBLE_DEVICES":"",
           "OMP_NUM_THREADS":str(job["threads"])}
    response = subprocess.Popen([sys.executable,"-m","model_pool_mcp.worker"],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env,start_new_session=True)
    try:
        selected = trace.receipt.decision.selection.target
        stamp = trace.stamp()
        trace.update(state="running", target=selected, assignment_id=uuid4().hex,
                     assigned_at=stamp, execution_started_at=stamp, owned=True, release_status="pending")
        stdout, stderr = response.communicate(json.dumps(job), timeout=timeout)
    except BaseException as exc:
        _release_worker(response, trace)
        if isinstance(exc, subprocess.TimeoutExpired):
            if diagnostics and exc.stderr:
                stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
                print(stderr[-16384:], file=sys.stderr)
            raise PoolError("timeout", f"{capability} worker timed out") from None
        raise
    else:
        # communicate() drained the pipes and waited for the isolated child.
        trace.update(persist=False, release_status="confirmed", released_at=trace.stamp())
    if diagnostics and stderr:
        print(stderr[-16384:], file=sys.stderr)
    if response.returncode:
        raise PoolError("worker_failure", f"{capability} worker exited with code {response.returncode}")
    try:
        payload = json.loads(stdout)
    except ValueError:
        raise PoolError("worker_failure", "Invalid worker output") from None
    trace.update(persist=False, **{field: payload.get(field) for field in (
        "worker_pipeline_ms", "cpu_core_seconds", "peak_worker_rss_kib",
    )})
    if "error" in payload:
        if job.get("embedding_shape"):
            compute.shadow(trace, req.language)
        raise PoolError(payload["error"]["code"], payload["error"]["message"])
    if job.get("embedding_shape"):
        compute.shadow(trace, req.language, embedding_shape=payload.get("embedding_shape"))
    result = payload["result"]
    if capability in ("embed","embed_code"):
        suffix = "onnx-fp32:e5-mean-l2-v1" if capability == "embed" else "onnx-int8:jina-code-mean-l2-v1"
        result["representation_id"] = f'{provenance["source"]}@{provenance["revision"]}:{suffix}' 
    return {"capability": capability, "provenance": provenance,
                    "elapsed_ms": round((time.monotonic() - started) * 1000),
                    "peak_worker_rss_kib": payload.get("peak_worker_rss_kib"), "result": result}

def _release_worker(response, trace):
    started = time.monotonic()
    requested = trace.stamp()
    status = "unknown"
    try:
        try:
            os.killpg(response.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            response.communicate(timeout=2)
            status = "confirmed"
        except subprocess.TimeoutExpired:
            # Descendants outside the operation group may still hold a pipe.
            response.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        if trace.receipt.owned:
            trace.update(persist=False, release_requested_at=requested,
                         released_at=trace.stamp() if status == "confirmed" else None,
                         release_status=status, teardown_ms=(time.monotonic() - started) * 1000)


def execute(req: Request, *, diagnostics: bool = False) -> dict:
    request_id = uuid4().hex
    operation_index = 0

    def run_step(capability, request):
        nonlocal operation_index
        index = operation_index
        operation_index += 1
        with compute.local_attempt(request_id, index, capability, request.inputs) as trace:
            return _run_worker(capability, request, trace, diagnostics=diagnostics)

    try:
        try:
            steps = plan(req)
        except PoolError as exc:
            if exc.code != "ambiguous_request" or not req.prompt:
                raise
            from .planner import eligible_intents
            options = eligible_intents(req)
            if not 2 <= len(options) <= 16:
                raise
            # Reuse the fixed NLI provider for bounded semantic intent classification.
            # Scores are not calibrated; abstain rather than guessing on ambiguous cases.
            with execution_slot():
                classifier = Request(capabilities=["classify_intent"],language=req.language,
                    inputs={"text":req.prompt,"labels":list(options)})
                choice = run_step("classify_intent", classifier)
                selection = choice["result"]["selection"]
                if selection is None:
                    raise PoolError("ambiguous_request","Specify capability explicitly; semantic intent classifier abstained")
                steps = [options[selection]]
                results = [run_step(steps[0], req)]
            return {"schema_version":1,"status":"ok","operations":results,"planning":{"method":"experimental_nli","selection":choice}}
        with execution_slot():
            results = [run_step(capability, req) for capability in steps]
        return {"schema_version": 1, "status": "ok", "operations": results}
    except PoolError as exc:
        return {"schema_version": 1, "status": "error", "error": {"code": exc.code, "message": str(exc)}}
