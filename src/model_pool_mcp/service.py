import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec

from .catalog import candidate, catalog, installed, root, status
from .contracts import PoolError, Request
from .planner import plan
from .resources import available_mib, gpu, supervise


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


def resolve(capability: str, language: str) -> tuple[dict, dict]:
    matches = [
        model
        for model in catalog()
        if model["installable"] and capability in model["capabilities"] and language in model["languages"]
    ]
    if not matches:
        raise PoolError("not_supported", f"No implemented provider for {capability}")
    budget = get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 6000, 256, 65536)
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    available = available_mib()
    ready = [
        (
            model,
            installed(model) if all(installed(candidate(dep)) for dep in model.get("requires", [])) else None,
        )
        for model in matches
    ]
    if not any(record for _, record in ready):
        raise PoolError("model_unavailable", f"Install catalog provider for {capability} using the admin CLI")
    for model, record in ready:
        estimate = model["estimated_peak_mib"]
        if record and estimate is not None and estimate <= budget and available >= estimate + reserve:
            return model, record
    raise PoolError("resource_budget", "Estimated memory admission failed; no qualified fallback")


BUILTINS = {
    "inspect_python": "python-ast",
    "inspect_code": "tree-sitter/sqlglot",
    "solve_linear": "sympy",
    "check_constraints": "z3",
    "optimize_selection": "ortools",
    "estimate_rate": "scipy-beta",
    "analyze_video": "pyav",
    "read_page": "pdfium",
    "forecast": "rolling-mae",
    "detect_anomalies": "sklearn-isolationforest",
}


def discover() -> dict:
    packages = {
        "onnx": "onnxruntime",
        "entities": "gliner",
        "documents": "docling",
        "audio": "faster_whisper",
        "vision": "PIL",
        "video": "av",
        "statistics": "scipy",
        "code": "tree_sitter",
        "sql": "sqlglot",
        "math": "sympy",
        "constraints": "z3",
        "optimization": "ortools",
        "ml": "sklearn",
    }
    return {
        "schema_version": 1,
        "models": status(),
        "builtins": list(BUILTINS),
        "storage_path": str(root()),
        "engine_dependencies": {
            **{k: find_spec(v) is not None for k, v in packages.items()},
            "tesseract": bool(shutil.which("tesseract")),
        },
        "transport": "stdio",
        "available_mib": available_mib(),
        "gpu": gpu(),
        "assistance_enabled": bool(os.getenv("MODEL_POOL_OLLAMA_PORT")),
        "policy": "experimental; CPU only; one worker at a time; no automatic downloads",
    }


def _run_step(capability: str, req: Request, *, diagnostics: bool = False, local_file=None) -> dict:
    started = time.monotonic()
    job = {
        "capability": capability,
        "inputs": req.inputs.model_dump(),
        "language": req.language,
        "threads": get_int("MODEL_POOL_THREADS", 2, 1, 16),
        "diagnostics": diagnostics,
    }
    budget = get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 6000, 256, 65536)
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    if capability in BUILTINS:
        estimate = {"inspect_python": 128, "inspect_code": 256, "analyze_video": 5000}.get(capability, 512)
        if estimate > budget or available_mib() < reserve + estimate:
            raise PoolError("resource_budget", "Insufficient capacity for engine")
        job["engine"] = "builtin"
        from . import __version__

        provenance = {
            "engine": BUILTINS[capability],
            "revision": __version__,
            "python": sys.version.split()[0],
        }
        if capability in ("read_page", "analyze_video"):
            job["local_file"] = local_file
            job["providers"] = {}
            provenance["components"] = {}
            steps = (
                ("ocr",)
                if capability == "read_page"
                else ("ocr", "transcribe", "detect_objects", "embed_image")
            )
            for step in steps:
                try:
                    model, lock = resolve(step, req.language)
                except PoolError as exc:
                    if exc.code not in ("resource_budget", "model_unavailable", "not_supported"):
                        raise
                    continue
                job["providers"][step] = str(root() / "models" / model["id"] / "snapshot")
                provenance["components"][step] = {"id": model["id"], "revision": lock["revision"]}
    else:
        model, lock = resolve(capability, req.language)
        job["directory"] = str((root() / "models" / model["id"] / "snapshot").resolve())
        job["engine"] = model["engine"]
        job["dependencies"] = {
            dep: str((root() / "models" / dep / "snapshot").resolve()) for dep in model.get("requires", [])
        }
        job["artifacts"] = {name.rsplit("/", 1)[-1]: name for name in model["files"]}
        if "onnx/model_quantized.onnx" in model["files"]:
            job["artifacts"]["model.onnx"] = "onnx/model_quantized.onnx"
        provenance = {
            "model": model["id"],
            "source": model["source"],
            "engine": model["engine"],
            "revision": lock["revision"],
            "qualification": "experimental",
            "dependencies": {dep: installed(candidate(dep))["revision"] for dep in model.get("requires", [])},
        }
    packages = {
        "inspect_code": ["sqlglot"]
        if req.inputs.code_language == "sql"
        else ["tree-sitter", "tree-sitter-" + (req.inputs.code_language or ""), "ruff"],
        "forecast": ["numpy", "scikit-learn"],
        "estimate_rate": ["scipy"],
        "detect_anomalies": ["scikit-learn"],
        "check_constraints": ["z3-solver"],
        "solve_linear": ["sympy"],
        "optimize_selection": ["ortools"],
        "analyze_video": ["av", "onnxruntime", "faster-whisper"],
        "transcribe": ["faster-whisper", "av", "ctranslate2"],
        "extract_entities": ["gliner", "torch", "transformers", "sentencepiece"],
        "analyze_document": ["docling", "docling-core"],
        "read_page": ["pypdfium2"],
        "ocr": [],
        "inspect_python": [],
    }
    provenance["packages"] = {}
    for package in packages.get(capability, ["onnxruntime", "tokenizers"]):
        try:
            provenance["packages"][package] = version(package)
        except PackageNotFoundError:
            provenance["packages"][package] = None
    timeout = get_int(
        "MODEL_POOL_TIMEOUT_SECONDS",
        min(600, 60 + 2 * req.inputs.video_seconds)
        if capability == "analyze_video"
        else 180
        if capability in ("analyze_document", "transcribe", "extract_entities")
        else 60,
        1,
        600,
    )
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "CUDA_VISIBLE_DEVICES": "",
        "OMP_NUM_THREADS": str(job["threads"]),
        "OPENBLAS_NUM_THREADS": str(job["threads"]),
        "MKL_NUM_THREADS": str(job["threads"]),
    }
    response = subprocess.Popen(
        [sys.executable, "-m", "model_pool_mcp.worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        start_new_session=True,
    )
    stdout, stderr, peak = supervise(response, json.dumps(job), timeout, budget, reserve)
    if diagnostics and stderr:
        print(stderr[-16384:], file=sys.stderr)
    if response.returncode:
        raise PoolError("worker_failure", f"{capability} worker exited with code {response.returncode}")
    try:
        payload = json.loads(stdout)
    except ValueError:
        raise PoolError("worker_failure", "Invalid worker output") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("result", payload.get("error")), dict):
        raise PoolError("worker_failure", "Malformed worker payload")
    if "error" in payload:
        raise PoolError(payload["error"]["code"], payload["error"]["message"])
    result = payload["result"]
    if capability == "forecast":
        provenance["method"] = result["method"]
    if capability == "embed_image":
        result["representation_id"] = f"{provenance['source']}@{provenance['revision']}:clip-int8-l2-v1"
    if capability in ("embed", "embed_code"):
        suffix = "onnx-fp32:e5-mean-l2-v1" if capability == "embed" else "onnx-int8:jina-code-mean-l2-v1"
        result["representation_id"] = f"{provenance['source']}@{provenance['revision']}:{suffix}"
    return {
        "capability": capability,
        "provenance": provenance,
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "timings": payload.get("timings", {}),
        "peak_tree_rss_kib": max(peak, payload.get("peak_worker_rss_kib", 0)),
        "peak_worker_rss_kib": payload.get("peak_worker_rss_kib"),
        "result": result,
    }


def execute(req: Request, *, diagnostics: bool = False) -> dict:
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
                classifier = Request(
                    capabilities=["classify_intent"],
                    language=req.language,
                    inputs={"text": req.prompt, "labels": list(options)},
                )
                choice = _run_step("classify_intent", classifier, diagnostics=diagnostics)
                selection = choice["result"]["selection"]
                if selection is None:
                    raise PoolError(
                        "ambiguous_request",
                        "Specify capability explicitly; semantic intent classifier abstained",
                    )
                steps = [options[selection]]
                response = compose(req, steps, diagnostics)
                response["planning"] = {"method": "experimental_nli", "selection": choice}
                return response
        with execution_slot():
            return compose(req, steps, diagnostics)
    except PoolError as exc:
        return {"schema_version": 1, "status": "error", "error": {"code": exc.code, "message": str(exc)}}


def video_file(path, language="multilingual", query=None, seconds=180, diagnostics=False):
    """CLI only. Never accept filesystem paths in a consumer request."""
    ext = path.suffix.lower().lstrip(".")
    if ext not in {"mp4", "mov", "mkv", "webm"} or not path.is_file():
        raise PoolError("invalid_input", "Expected a local video file")
    req = Request(
        capabilities=["analyze_video"],
        language=language,
        inputs={"file_type": ext, "query": query, "video_seconds": seconds},
    )
    with execution_slot():
        operation = _run_step("analyze_video", req, local_file=str(path.resolve()), diagnostics=diagnostics)
    return {
        "schema_version": 1,
        "status": "partial" if operation["result"]["errors"] else "ok",
        "operations": [operation],
    }


def compose(req, steps, diagnostics):
    from .auxiliary import assist

    results = []
    errors = []
    for step in steps:
        try:
            active = req
            source = None
            if step == "verify_claim" and not req.inputs.evidence:
                ranking = next((x for x in results if x["capability"] == "rerank"), None)
                if not ranking:
                    raise PoolError("missing_evidence", "No ranking available")
                source = ranking["result"]["ranking"][0]["index"]
                active = req.model_copy(
                    update={"inputs": req.inputs.model_copy(update={"evidence": req.inputs.passages[source]})}
                )
            op = _run_step(step, active, diagnostics=diagnostics)
            if source is not None:
                op["provenance"]["passage_index"] = source
                op["result"]["limitations"].append("Only the highest ranked passage was checked.")
            results.append(op)
            errors.extend(op["result"].get("errors", []))
        except PoolError as exc:
            if not req.allow_partial or exc.code in ("resource_budget", "timeout", "invalid_config"):
                raise
            errors.append({"capability": step, "code": exc.code, "message": str(exc)})
    if not results:
        return {"schema_version": 1, "status": "error", "error": errors[0], "errors": errors}
    response = {
        "schema_version": 1,
        "status": "partial" if errors else "ok",
        "operations": results,
        "planning": {"method": "explicit" if req.capabilities else "rules", "steps": steps},
    }
    if errors:
        response["errors"] = errors
    extra = assist(
        req,
        results,
        get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 6000, 256, 65536),
        get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536),
    )
    if extra:
        response["assistance"] = extra
    return response


def page_file(path, page=1, language="multilingual", diagnostics=False):
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise PoolError("invalid_input", "Expected a local PDF")
    req = Request(capabilities=["read_page"], language=language, inputs={"file_type": "pdf", "page": page})
    with execution_slot():
        operation = _run_step("read_page", req, local_file=str(path.resolve()), diagnostics=diagnostics)
    return {"schema_version": 1, "status": "ok", "operations": [operation]}
