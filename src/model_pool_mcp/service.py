import fcntl
import json
import math
import os
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec

from .catalog import (
    candidate,
    catalog,
    installed,
    profile,
    root,
    status,
    usable_dependencies,
)
from .contracts import PoolError, Request
from .families import FAMILY, inventory, timing_exclusion
from .policy import (
    admission_limits,
    check_profile,
    consumer_scope,
    excluded_models,
    limits,
    provider_floor,
    verify_models,
)
from .resources import WorkerBudget, available_mib, gpu, ram_ceiling, supervise
from .governor import configured_worker_slot
from .registry import embedding_representation, embedding_suffix


class NoMatches(PoolError):
    """A completed search returned no matches. Keep costs, never result data."""

    def __init__(self, capability, provider, revision, peak_kib, elapsed_ms):
        message = (
            "No text recognized"
            if capability == "ocr"
            else "No matches above the model threshold"
        )
        super().__init__("empty_result", message)
        self.operation = {
            "capability": capability,
            "error": self.code,
            "provenance": {"model": provider, "revision": revision},
            "peak_tree_rss_kib": peak_kib,
            "elapsed_ms": elapsed_ms,
        }


def _completed_empty_search(capability, engine, payload):
    field = {
        ("detect_objects", "vision-onnx-cpu"): "objects",
        ("extract_entities", "gliner-cpu"): "entities",
    }.get((capability, engine))
    if not field or payload["result"].get(field) != []:
        return False
    timings = payload.get("timings")
    peak = payload.get("peak_worker_rss_kib")
    return (
        type(peak) is int
        and peak > 0
        and isinstance(timings, dict)
        and all(
            type(timings.get(key)) is int and timings[key] >= 0
            for key in ("load_ms", "inference_ms", "provider_ms")
        )
        and abs(timings["load_ms"] + timings["inference_ms"] - timings["provider_ms"])
        <= 1
    )


class ClaimLimit(PoolError):
    """Only a measured tokenizer refusal can establish zero model loads."""

    def __init__(self, indices, provider, revision, peak_kib, elapsed_ms):
        super().__init__("token_limit", "Claim pair token limit exceeded")
        self.operation = {
            "capability": "verify_claim",
            "error": self.code,
            "peak_tree_rss_kib": peak_kib,
            "claim_preflight": {
                "rejected_indices": indices,
                "provider": provider,
                "revision": revision,
                "elapsed_ms": elapsed_ms,
            },
        }


class EncoderLimit(PoolError):
    """A loaded encoder rejected input. Keep costs separate from evidence."""

    def __init__(self, capability, provider, revision, peak_kib, elapsed_ms):
        super().__init__("token_limit", "Encoder token limit exceeded")
        self.operation = {
            "capability": capability,
            "error": self.code,
            "provenance": {"model": provider, "revision": revision},
            "peak_tree_rss_kib": peak_kib,
            "elapsed_ms": elapsed_ms,
        }


class RepeatedSpeech(PoolError):
    """A completed but rejected decode. Never retain the hypothesis or message."""

    def __init__(self, provider, revision, peak_kib, elapsed_ms):
        super().__init__("speech_repetition", "Rapid repetition in transcript")
        self.operation = {
            "capability": "transcribe",
            "error": self.code,
            "provenance": {
                "model": provider,
                "revision": revision,
                "speech_decoding": "fixed",
                "speech_repetition_guard": True,
            },
            "peak_tree_rss_kib": peak_kib,
            "elapsed_ms": elapsed_ms,
        }


def get_int(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        if not low <= value <= high:
            raise ValueError()
        return value
    except ValueError:
        raise PoolError("invalid_config", f"Invalid {name}") from None


@contextmanager
def execution_slot(
    *, wait_ms=0, check=None, native=False, queue_ms=0, queue_per_consumer=False
):
    """Keep admission fail-fast unless the trusted launcher enables a short wait."""
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    path = base / ("native.lock" if native else "execution.lock")
    with ExitStack() as stack:
        if queue_ms:
            from .admission import ordered_acquire

            end = time.monotonic() + queue_ms / 1000
            if queue_per_consumer:
                scope = consumer_scope()
                if scope is None:
                    raise PoolError("invalid_config", "Missing launcher identity")
                turn = base / f"{path.stem}-{scope}.lock"
                group = stack.enter_context(turn.open("a"))
                ordered_acquire(turn, group, end, check)
            lock = stack.enter_context(path.open("r" if path.exists() else "a"))
            ordered_acquire(path, lock, end, check)
            # Recheck grants even if registration encountered no other tickets.
            yield True
            return
        lock = stack.enter_context(path.open("r" if path.exists() else "a"))
        end = time.monotonic() + wait_ms / 1000
        waited = False
        while True:
            if check:
                check()
            if waited and time.monotonic() >= end:
                raise PoolError("busy", "Execution slot wait expired")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise PoolError(
                        "busy",
                        "Another operation is using this model pool; retry later",
                    ) from None
                waited = True
                time.sleep(min(0.001, remaining))
        try:
            if check:
                check()
            yield waited
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


class WorkerMemory:
    """Video releases its vision sessions before loading the audio model."""

    def __init__(self):
        self.base = 512
        self.visual = self.base
        self.peak = self.base

    def committed(self, capability):
        return self.base if capability == "transcribe" else self.visual

    def admit(self, capability, model):
        total = self.committed(capability) + model["estimated_peak_mib"]
        if capability != "transcribe":
            self.visual = total
        self.peak = max(self.peak, total)
        return total


def _excluded_model(model, by_id, excluded):
    """Block an entire provider if the request denies any of its dependencies."""
    if model["id"] in excluded:
        return "excluded_model"
    pending = list(model.get("requires", ()))
    visited = set()
    while pending:
        name = pending.pop()
        if name in excluded:
            return "excluded_dependency"
        if name not in visited:
            visited.add(name)
            pending.extend(by_id.get(name, {}).get("requires", ()))
    return None


class ProviderRefusal(PoolError):
    """The catalog rejected this request before a worker could be started."""


PROVIDER_UNAVAILABLE = frozenset(
    {
        "dependency_missing",
        "model_excluded",
        "model_unavailable",
        "not_supported",
        "quality_threshold",
        "resource_budget",
    }
)

_RUNTIME_MODULES = {
    "onnx-cpu": ("numpy", "onnxruntime", "tokenizers"),
    "vision-onnx-cpu": ("numpy", "onnxruntime", "PIL"),
    "ctranslate2-cpu": ("numpy", "av", "faster_whisper", "ctranslate2"),
    "gliner-cpu": ("torch", "gliner", "transformers", "sentencepiece"),
    "docling-cpu": ("docling", "docling_core"),
    "tesseract-cpu": ("numpy", "PIL"),
}


def missing_runtime(engine, *, image_query=False, file_type=None):
    """Check top-level modules without importing worker libraries or loading weights."""
    modules = _RUNTIME_MODULES.get(engine, ())
    pdf = engine == "docling-cpu" and file_type == "pdf"
    if engine == "vision-onnx-cpu" and image_query:
        modules += ("tokenizers",)
    if pdf:
        modules += ("pypdfium2",)
    missing = [name for name in modules if find_spec(name) is None]
    if (engine == "tesseract-cpu" or pdf) and not shutil.which("tesseract"):
        missing.append("tesseract")
    return missing


def resolve(
    capability: str,
    language: str,
    *,
    minimum=None,
    rejected=None,
    comparison=None,
    locale=None,
    committed_mib=0,
    policy=None,
    provider_id=None,
    image_query=False,
    file_type=None,
) -> tuple[dict, dict]:
    if policy and capability in policy.exclude:
        raise ProviderRefusal("excluded", "Operation forbidden")
    matches = []
    models = catalog()
    if capability == "embed" and provider_id is None:
        provider_id = next(
            (model["id"] for model in models if model.get("external_default")), None
        )
    excluded = set(excluded_models())
    if policy:
        excluded.update(policy.exclude_models)
    by_id = {m["id"]: m for m in models}
    blocked = False
    for model in models:
        if not model["installable"] or capability not in model["capabilities"]:
            continue
        if model.get("external_representation") and provider_id != model["id"]:
            continue
        if provider_id is not None and model["id"] != provider_id:
            continue
        if language not in model["languages"]:
            reason = "language"
        elif model.get("locale") and model["locale"] != locale:
            reason = "locale"
        elif excluded and (reason := _excluded_model(model, by_id, excluded)):
            blocked = True
        else:
            matches.append(model)
            continue
        if rejected is not None:
            rejected.append({"id": model["id"], "reason": reason})
    if not matches:
        if blocked:
            raise ProviderRefusal("model_excluded", "All matching providers excluded")
        raise ProviderRefusal(
            "not_supported", f"No implemented provider for {capability}"
        )
    budget = get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 6000, 256, 65536)
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    available = available_mib()
    ready = []
    for model in matches:
        deps = usable_dependencies(model, by_id, installed)
        if deps is None:
            ready.append((model, None))
            continue
        if deps:
            model = {**model, "requires": deps}
        ready.append((model, installed(model)))
    if not any(record for _, record in ready):
        if rejected is not None:
            rejected.extend({"id": m["id"], "reason": "unavailable"} for m, _ in ready)
        raise ProviderRefusal(
            "model_unavailable",
            f"Install catalog provider for {capability} using the admin CLI",
        )
    levels = {"disabled": -1, "experimental": 0, "qualified": 1, "preferred": 2}
    minimum = provider_floor(
        capability, language, minimum if minimum is not None else "experimental"
    )
    if policy:
        budget = min(budget, policy.max_mib)
        minimum = max(minimum, policy.minimum_quality, key=levels.get)
        if policy.profile == "reproducible":
            minimum = max(minimum, "qualified", key=levels.get)
    reproducible = policy and policy.profile == "reproducible"
    ceiling = budget if reproducible else ram_ceiling(budget, reserve, available)
    if comparison is not None:
        comparison.update(
            family=FAMILY[capability],
            minimum_quality=minimum,
            budget_mib=budget,
            committed_mib=committed_mib,
            shadow_provider=None,
            admissible=[],
        )
    choices = []
    quality_blocked = False
    runtime_blocked = False
    for model, record in ready:
        estimate = model["estimated_peak_mib"]
        card = profile(
            model, capability, language, record["revision"] if record else None
        )
        reason = None
        if not record:
            reason = "unavailable"
        elif (
            model["status"] == "disabled"
            or levels.get(card["status"], -1) < levels[minimum]
        ):
            reason = "quality"
            quality_blocked = True
        elif not estimate or estimate + committed_mib > ceiling:
            reason = "combined_budget" if committed_mib else "resource_budget"
        elif missing := missing_runtime(
            model.get("engine"),
            image_query=capability == "embed_visual_query"
            or (capability == "embed_image" and image_query),
            file_type=file_type,
        ):
            runtime_blocked = True
            if rejected is not None:
                rejected.append(
                    {
                        "id": model["id"],
                        "reason": "dependency_missing",
                        "missing": missing,
                    }
                )
            continue
        if reason:
            if rejected is not None:
                rejected.append({"id": model["id"], "reason": reason})
            continue
        if comparison is not None:
            comparison["admissible"].append(
                {
                    "id": model["id"],
                    "revision": record["revision"],
                    "status": card["status"],
                    "samples": card["samples"],
                    "estimated_peak_mib": estimate,
                    "observed_latency_ms": card["latency_ms"],
                    "dependencies": list(model.get("requires", [])),
                }
            )
        choices.append(
            (
                (
                    model.get("locale") != locale if locale else False,
                    # An explicitly enabled language-specific profile takes
                    # precedence over general multilingual fallbacks.
                    bool(model.get("opt_in_env"))
                    if capability == "embed"
                    else not bool(model.get("opt_in_env")),
                    estimate,
                    card["latency_ms"] or float("inf"),
                    -levels[card["status"]],
                ),
                model,
                record,
            )
        )
    if choices:
        choices.sort(key=lambda c: c[0])
        if comparison is not None:
            # A recommendation for offline review only. Do not rank incompatible
            # pilot metrics (e.g. F1, accuracy, word error rate) against each other.
            seconds = limits(policy)["budget_seconds"] if policy else None
            qualified = []
            for item in comparison["admissible"]:
                latency = item["observed_latency_ms"]
                if levels[item["status"]] < levels["qualified"]:
                    item["shadow_exclusion"] = "quality"
                elif exclusion := timing_exclusion(item):
                    item["shadow_exclusion"] = exclusion
                elif seconds is not None and latency > seconds * 1000:
                    item["shadow_exclusion"] = "deadline"
                elif item["estimated_peak_mib"] + committed_mib > available - reserve:
                    item["shadow_exclusion"] = "memory"
                else:
                    qualified.append(item)
            comparison["shadow_provider"] = min(
                qualified,
                key=lambda c: (
                    c["observed_latency_ms"],
                    c["estimated_peak_mib"],
                    -levels[c["status"]],
                    c["id"],
                ),
                default={},
            ).get("id")
        if rejected is not None:
            rejected.extend(
                {
                    "id": m["id"],
                    "reason": "locale"
                    if locale
                    and choices[0][1].get("locale") == locale
                    and not m.get("locale")
                    else "research_fallback"
                    if capability == "embed" and m.get("opt_in_env")
                    else "language_profile"
                    if choices[0][1].get("opt_in_env") and not m.get("opt_in_env")
                    else "cost",
                }
                for _, m, _ in choices[1:]
            )
        if (
            reproducible
            and choices[0][1]["estimated_peak_mib"] + committed_mib
            > available - reserve
        ):
            raise ProviderRefusal(
                "resource_budget", "Pinned provider exceeds available memory"
            )
        return choices[0][1:]
    if runtime_blocked:
        raise ProviderRefusal("dependency_missing", "Provider runtime is incomplete")
    if quality_blocked:
        raise ProviderRefusal(
            "quality_threshold", "No provider meets the qualification policy"
        )
    raise ProviderRefusal(
        "resource_budget", "No admissible provider within quality and resource limits"
    )


BUILTINS = {
    "inspect_python": "python-ast",
    "inspect_code": "tree-sitter/sqlglot",
    "solve_linear": "sympy",
    "check_constraints": "z3",
    "optimize_selection": "ortools",
    "estimate_rate": "scipy-beta",
    "analyze_video": "pyav",
    "media_info": "pyav",
    "detect_speech_activity": "faster-whisper-silero-vad",
    "embed_acoustic": "acoustic-texture",
    "read_sheet": "openpyxl-read-only",
    "image_signature": "luminance-differences",
    "count_pages": "pdfium",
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
    from .graph import contracts

    admission = admission_limits()
    models = status()
    for model in models:
        if missing := missing_runtime(model["engine"]):
            model["missing_runtime"] = missing
    return {
        "schema_version": 1,
        "contracts": contracts(),
        "interfaces": ["ask", "analyze", "preview", "capabilities"],
        "policy_version": 1,
        "exclude_models": "policy.exclude_models denies catalog IDs, including dependencies. Never enables providers.",
        "admission": admission,
        "models": models,
        "families": inventory(models, exclude_models=admission["exclude_models"]),
        "builtins": list(BUILTINS),
        "storage_path": None if consumer_scope() else str(root()),
        "engine_dependencies": {
            **{k: find_spec(v) is not None for k, v in packages.items()},
            "tesseract": bool(shutil.which("tesseract")),
        },
        "transport": "stdio",
        "available_mib": available_mib(),
        "free_storage_mib": shutil.disk_usage(root() if root().exists() else ".").free
        // 1024**2,
        "load_average": os.getloadavg(),
        "gpu": gpu(),
        "assistance_enabled": False,
        "experimental_endpoint_configured": bool(os.getenv("MODEL_POOL_OLLAMA_PORT")),
        "policy": "Experimental CPU execution. One worker at a time. Optional separate native slot. No automatic downloads.",
    }


def _run_step(
    capability: str,
    req: Request,
    *,
    diagnostics: bool = False,
    local_file=None,
    stream=None,
    options=None,
    deadline=None,
    cancelled=None,
    check_access=None,
) -> dict:
    started = time.monotonic()
    admitted = limits(req.policy)
    job = {
        "capability": capability,
        "supervisor_pid": os.getpid(),
        "inputs": req.inputs.model_dump(),
        "language": req.language,
        "threads": admitted["threads"],
        "diagnostics": diagnostics,
    }
    budget = admitted["budget_mib"]
    reserve = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
    options = options or {}
    validation_inputs = req.inputs
    if capability == "embed" and options.get("additional_passages"):
        # Internal file alignment only. The encoder streams one passage at a
        # time, so adjacent batches can share a load without padding the batch.
        texts = [*req.inputs.texts, *options["additional_passages"]]
        from .search import LINE_LIMIT

        limit = LINE_LIMIT if req.inputs.alignment_unit == "line" else 900
        if (
            len(req.inputs.texts) != 16
            or len(texts) > 128
            or any(not text.strip() or len(text) > limit for text in texts)
        ):
            raise PoolError("invalid_input", "Invalid alignment batch")
        validation_inputs = req.inputs.model_copy(update={"texts": texts})
        job["inputs"]["texts"] = texts
        options = {k: v for k, v in options.items() if k != "additional_passages"}
    job["options"] = options
    if capability == "embed" and options.get("pool_fragments"):
        job["inputs"]["pool_fragments"] = True
    locale = options.get("speech_locale")
    if stream is not None:
        local_file = f"/proc/self/fd/{stream.fileno()}"
    job["local_file"] = local_file
    rejected = []
    if capability in req.policy.exclude:
        raise PoolError("excluded", "Operation forbidden")
    if capability == "embed_acoustic" and req.policy.minimum_quality != "experimental":
        raise PoolError("quality_threshold", "Acoustic encoding is experimental")
    acoustic_provider = None
    if capability == "embed_acoustic" and req.inputs.acoustic_representation == "encoder_mean":
        from .acoustics import ENCODER

        acoustic_provider = ENCODER
    if capability == "read_sheet" and req.policy.minimum_quality != "experimental":
        raise PoolError("quality_threshold", "Worksheet extraction is experimental")
    if capability == "image_signature" and req.policy.minimum_quality != "experimental":
        raise PoolError("quality_threshold", "Image signature search is experimental")
    if req.policy.minimum_quality != "experimental" and (
        capability == "detect_speech_activity"
        or capability == "analyze_video" and req.inputs.video_cut_mode == "sensitive"
    ):
        raise PoolError("quality_threshold", "This media detection mode is experimental")
    if capability in BUILTINS and acoustic_provider is None:
        estimate = {
            "inspect_python": 128,
            "inspect_code": 256,
            "analyze_video": 512,
            "embed_acoustic": 256 if req.inputs.acoustic_segment_ms else 128,
            "detect_speech_activity": 256,
        }.get(capability, 512)
        if estimate > budget or available_mib() < reserve + estimate:
            raise ProviderRefusal("resource_budget", "Insufficient capacity for engine")
        job["engine"] = "builtin"
        from . import __version__

        provenance = {
            "engine": BUILTINS[capability],
            "revision": __version__,
            "python": sys.version.split()[0],
        }
        if capability in ("read_page", "analyze_video"):
            memory = WorkerMemory()
            job["local_file"] = local_file
            job["providers"] = {}
            provenance["components"] = {}
            steps = (
                ("ocr",)
                if capability == "read_page"
                else ("ocr", "transcribe", "detect_objects", "embed_image")
            )
            if "tasks" in options:
                steps = options["tasks"]
            for step in steps:
                if step in req.policy.exclude:
                    continue
                try:
                    model, lock = resolve(
                        step,
                        (req.inputs.ocr_language or req.language)
                        if step == "ocr"
                        else req.language,
                        rejected=rejected,
                        policy=req.policy,
                        locale=locale if step == "transcribe" else None,
                        committed_mib=memory.committed(step),
                        image_query=bool(req.inputs.query),
                    )
                    memory.admit(step, model)
                except PoolError as exc:
                    if (
                        req.policy.profile == "reproducible"
                        and capability == "analyze_video"
                    ):
                        raise
                    if exc.code not in PROVIDER_UNAVAILABLE:
                        raise
                    continue
                if step == "transcribe":
                    job["asr_provider"] = model["id"]
                job["providers"][step] = str(
                    root() / "models" / model["id"] / "snapshot"
                )
                provenance["components"][step] = {
                    "id": model["id"],
                    "revision": lock["revision"],
                }
            provenance["estimated_peak_mib"] = memory.peak
    else:
        model, lock = resolve(
            capability,
            req.language,
            rejected=rejected,
            policy=req.policy,
            locale=locale if capability == "transcribe" else None,
            image_query=bool(req.inputs.query),
            file_type=req.inputs.file_type,
            provider_id=options.get("encoder")
            if capability == "embed"
            else options.get("speech_provider")
            if capability == "transcribe"
            else acoustic_provider,
        )
        if capability == "transcribe":
            job["asr_provider"] = model["id"]
        job["directory"] = str((root() / "models" / model["id"] / "snapshot").resolve())
        job["engine"] = model["engine"]
        if capability == "embed":
            job["symmetric_embedding"] = embedding_suffix(model).startswith(
                "onnx-fp32:paraphrase-"
            )
            representation = embedding_representation(
                model, lock["revision"], pooled=bool(options.get("pool_fragments"))
            )
        elif capability == "embed_code":
            representation = f"{model['source']}@{lock['revision']}:onnx-int8:jina-code-mean-l2-v1"
        if capability in ("embed", "embed_code") and (
            (expected := req.inputs.expected_embedding_representation) is not None
            and representation != expected
        ):
            raise PoolError("representation_mismatch", "Selected embedding representation differs")
        job["dependencies"] = {
            dep: str((root() / "models" / dep / "snapshot").resolve())
            for dep in model.get("requires", [])
        }
        job["artifacts"] = {name.rsplit("/", 1)[-1]: name for name in model["files"]}
        if "onnx/model_quantized.onnx" in model["files"]:
            job["artifacts"]["model.onnx"] = "onnx/model_quantized.onnx"
        provenance = {
            "model": model["id"],
            "estimated_peak_mib": model["estimated_peak_mib"],
            "profile": profile(model, capability, req.language, lock["revision"]),
            "source": model["source"],
            "engine": model["engine"],
            "revision": lock["revision"],
            "qualification": profile(model, capability, req.language, lock["revision"])[
                "status"
            ],
            "dependencies": {
                dep: installed(candidate(dep))["revision"]
                for dep in model.get("requires", [])
            },
        }
    if job.get("asr_provider"):
        job["speech_repetition_guard"] = req.inputs.speech_repetition_guard
        job["fixed_speech"] = (
            req.policy.profile == "reproducible"
            or req.inputs.speech_decoding == "fixed"
            or job["asr_provider"] == "whisper-ep-x"
        )
    if "model" in provenance and model.get("external_representation"):
        from .provision import verify_snapshot

        def check_registry_verification():
            if cancelled is not None and cancelled.is_set():
                raise PoolError("cancelled", "Request cancelled")
            if deadline is not None and time.monotonic() >= deadline:
                raise PoolError("timeout", "Deadline during artifact verification")

        try:
            verification = verify_snapshot(model, lock, check=check_registry_verification)
        except OSError:
            raise PoolError("profile_mismatch", "External model files unavailable") from None
        if verification["status"] != "ok":
            raise PoolError("profile_mismatch", "External model digest verification failed")
        provenance["artifact_fingerprint"] = model["artifact_fingerprint"]
        provenance["license"] = model["license"]
        job["external_embedding"] = True
    if req.policy.profile == "reproducible":
        names = [entry["id"] for entry in provenance.get("components", {}).values()]
        if "model" in provenance:
            names.append(provenance["model"])
        if names:
            provenance["verified_models"] = verify_models(
                names, deadline=deadline, cancelled=cancelled
            )
            check_profile(req.policy)
    provenance["family"] = FAMILY[capability]
    provenance["rejected"] = rejected
    packages = {
        "media_info": ["av"],
        "detect_speech_activity": ["av", "numpy", "onnxruntime", "faster-whisper"],
        "embed_acoustic": ["av", "numpy", "faster-whisper", "ctranslate2"]
        if acoustic_provider else ["av", "numpy"],
        "read_sheet": ["openpyxl", "defusedxml"],
        "image_signature": ["pillow"],
        "count_pages": ["pypdfium2"],
        "inspect_code": ["sqlglot"]
        if req.inputs.code_language == "sql"
        else ["tree-sitter", "tree-sitter-" + (req.inputs.code_language or ""), "ruff"],
        "forecast": ["numpy"]
        if req.inputs.forecast_mode
        in ("phase", "phase_peak", "capacity_cost", "capacity_alert", "prequential")
        else [],
        "estimate_rate": ["scipy"],
        "detect_anomalies": ["numpy"]
        if req.inputs.anomaly_mode == "temporal"
        else ["scikit-learn"],
        "check_constraints": ["z3-solver"],
        "solve_linear": ["sympy"],
        "optimize_selection": ["ortools"],
        "analyze_video": ["av", "onnxruntime", "faster-whisper"],
        "detect_objects": ["numpy", "onnxruntime", "pillow"],
        "embed_visual_query": ["numpy", "onnxruntime", "tokenizers"],
        "embed_image": ["numpy", "onnxruntime", "pillow"]
        + (["tokenizers"] if req.inputs.query else []),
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
    # Resolving and verifying the model can take time. Recheck all grants on
    # the supervisor side, without adding them to the worker's input.
    with configured_worker_slot(job, provenance, budget_mib=budget) as host_fd:
        if check_access is not None:
            check_access()
        if deadline is not None:
            timeout = min(timeout, deadline - time.monotonic())
            if timeout <= 0:
                raise PoolError("timeout", "Request deadline exceeded")
        if cancelled and cancelled.is_set():
            raise PoolError("cancelled", "Request cancelled")
        descriptors = (stream.fileno(),) if stream else ()
        if host_fd is not None:
            descriptors += (host_fd,)
            provenance["host_policy"] = "fedora"
        response = subprocess.Popen(
            [sys.executable, "-m", "model_pool_mcp.worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            pass_fds=descriptors,
            start_new_session=True,
        )
        stdout, stderr, peak = supervise(
            response,
            json.dumps(job),
            timeout,
            budget,
            reserve,
            cancelled=cancelled,
            check_access=check_access,
        )
    if diagnostics and stderr:
        print(stderr[-16384:], file=sys.stderr)
    if response.returncode:
        raise PoolError(
            "worker_failure",
            f"{capability} worker exited with code {response.returncode}",
        )
    try:
        payload = json.loads(stdout)
    except ValueError:
        raise PoolError("worker_failure", "Invalid worker output") from None
    if (
        not isinstance(payload, dict)
        or ("result" in payload) == ("error" in payload)
        or not isinstance(payload.get("result", payload.get("error")), dict)
    ):
        raise PoolError("worker_failure", "Malformed worker payload")
    # ru_maxrss also captures short worker peaks between tree samples. Check
    # before interpreting a result, an empty search or a recoverable refusal.
    worker_peak = payload.get("peak_worker_rss_kib")
    measured = type(worker_peak) is int and worker_peak > 0
    if peak > budget * 1024:
        raise WorkerBudget("tree", budget, peak)
    if measured and worker_peak > budget * 1024:
        raise WorkerBudget("worker", budget, worker_peak)
    if "error" in payload:
        error = payload["error"]
        if error.get("code") == "resource_budget":
            raise WorkerBudget(
                "worker_refusal", budget, max(peak, worker_peak) if measured else peak
            )
        if not all(isinstance(error.get(k), str) for k in ("code", "message")):
            raise PoolError("worker_failure", "Malformed worker error")
        if "claim_preflight" in payload:
            indices = payload["claim_preflight"]
            if not (
                capability == "verify_claim"
                and job.get("engine") == "onnx-cpu"
                and req.inputs.claim_pairs
                and error["code"] == "token_limit"
                and set(payload) == {"claim_preflight", "error", "peak_worker_rss_kib"}
                and measured
                and isinstance(indices, list)
                and 0 < len(indices) <= len(req.inputs.claim_pairs)
                and all(
                    type(i) is int and 0 <= i < len(req.inputs.claim_pairs)
                    for i in indices
                )
                and sorted(set(indices)) == indices
            ):
                raise PoolError("worker_failure", "Invalid claim preflight")
            raise ClaimLimit(
                indices,
                provenance["model"],
                provenance["revision"],
                max(peak, worker_peak),
                round((time.monotonic() - started) * 1000),
            )
        if req.inputs.claim_pairs and error["code"] == "token_limit":
            # A legacy or late failure cannot prove when inference stopped.
            raise PoolError("token_limit", "Claim pair token limit exceeded")
        if (
            capability == "ocr"
            and job.get("engine") == "tesseract-cpu"
            and error["code"] == "empty_result"
            and payload.get("ocr_completed") is True
            and measured
        ):
            raise NoMatches(
                capability,
                provenance["model"],
                provenance["revision"],
                max(peak, worker_peak),
                round((time.monotonic() - started) * 1000),
            )
        if (
            capability in ("embed", "rerank")
            and job.get("engine") == "onnx-cpu"
            and payload["error"].get("code") == "token_limit"
            and payload.get("encoder_loaded") is True
            and measured
        ):
            raise EncoderLimit(
                capability,
                provenance["model"],
                provenance["revision"],
                max(peak, worker_peak),
                round((time.monotonic() - started) * 1000),
            )
        if (
            capability == "transcribe"
            and req.inputs.speech_recovery
            and job["fixed_speech"]
            and job["speech_repetition_guard"]
            and payload["error"].get("code") == "speech_repetition"
        ):
            raise RepeatedSpeech(
                provenance["model"],
                provenance["revision"],
                max(peak, worker_peak) if measured else peak,
                round((time.monotonic() - started) * 1000),
            )
        raise PoolError(payload["error"]["code"], payload["error"]["message"])
    if not measured:
        raise PoolError("worker_failure", "Invalid worker memory measurement")
    result = payload["result"]
    from .graph import validate, validate_entity_coverage

    if _completed_empty_search(capability, job.get("engine"), payload):
        if capability == "extract_entities":
            validate_entity_coverage(result, validation_inputs, set())
        raise NoMatches(
            capability,
            provenance["model"],
            provenance["revision"],
            max(peak, payload["peak_worker_rss_kib"]),
            round((time.monotonic() - started) * 1000),
        )

    if capability == "verify_claim" and options.get("contrast_locations"):
        from .search import reconcile

        locations = options["contrast_locations"]
        checks = result.get("checks")
        if (
            not isinstance(checks, list)
            or not 1 <= len(checks) == len(locations) == len(req.inputs.passages) <= 3
        ):
            raise PoolError("invalid_output", "Invalid evidence batch")
        for check in checks:
            validate(capability, check, req.inputs)
        expected = [
            (i, j)
            for j, right in enumerate(checks)
            for i, left in enumerate(checks[:j])
            if left["relation"] == right["relation"] != "neutral"
        ]
        pairs = result.get("pairs")
        if not isinstance(pairs, list) or len(pairs) != len(expected):
            raise PoolError("invalid_output", "Incomplete pair review")
        conflicts = []
        for pair, (i, j) in zip(pairs, expected, strict=True):
            if not isinstance(pair, list) or len(pair) != 3 or pair[:2] != [i, j]:
                raise PoolError("invalid_output", "Invalid review indices")
            validate(capability, pair[2], req.inputs)
            if pair[2]["relation"] == "contradiction":
                conflicts.append([locations[i]["index"], locations[j]["index"]])
        result = reconcile(
            checks,
            locations,
            req.inputs.passages,
            conflicts,
            sources=options.get("contrast_sources", 0),
            claim=req.inputs.claim,
        )
        provenance["pair_checks"] = len(pairs)
        result["no_anchor"] = options["no_anchor"]
        provenance["passage_indices"] = [loc["index"] for loc in locations]
    elif capability == "embed" and options.get("candidates"):
        scores = result.get("similarities")
        if (
            not isinstance(scores, list)
            or len(scores) != len(options["candidates"])
            or any(
                type(v) not in (int, float)
                or not -1.00001 <= v <= 1.00001
                or not math.isfinite(v)
                for v in scores
            )
        ):
            raise PoolError("invalid_output", "Invalid shortlist scores")
    else:
        validate(capability, result, validation_inputs)
    if capability == "embed" and options.get("pool_fragments"):
        counts = result.get("fragment_counts")
        if (
            not isinstance(counts, list)
            or len(counts) != len(options.get("candidates") or validation_inputs.texts)
            or not all(type(count) is int and 1 <= count <= 16 for count in counts)
        ):
            raise PoolError("invalid_output", "Invalid fragment counts")
        provenance["split_passages"] = sum(count > 1 for count in counts)
    if "components" in provenance:
        provenance["components"] = {
            k: v
            for k, v in provenance["components"].items()
            if k in payload.get("used", [])
        }
    if capability in ("ocr", "analyze_document") or "ocr" in provenance.get(
        "components", {}
    ):
        provenance["ocr_language"] = req.inputs.ocr_language or req.language
    if capability == "analyze_video":
        provenance["video_sampling"] = req.inputs.video_sampling
        provenance["video_cut_mode"] = req.inputs.video_cut_mode
    if req.inputs.media_window_ms is not None:
        window = list(req.inputs.media_window_ms)
        provenance["media_window_ms"] = window
        result["media_window_ms"] = window
        result["time_origin"] = "window_start"
    if capability == "detect_speech_activity":
        provenance["revision"] = provenance["packages"]["faster-whisper"]
    if capability == "transcribe":
        provenance["compute_type"] = options.get("speech_precision", "int8")
    if capability == "transcribe" or "transcribe" in provenance.get("components", {}):
        provenance["speech_decoding"] = "fixed" if job["fixed_speech"] else "adaptive"
        if job["speech_repetition_guard"]:
            provenance["speech_repetition_guard"] = True
    if capability == "detect_anomalies" and req.inputs.anomaly_mode == "temporal":
        provenance["engine"] = result["method"]
    if capability == "forecast":
        provenance["forecast_mode"] = req.inputs.forecast_mode
        if "validation_strategy" in result:
            provenance["engine"] = result["validation_strategy"]
        provenance["method"] = result["method"]
        if "alert_selection" in result:
            provenance["alert_selection"] = result["alert_selection"]
        provenance["participants"] = [
            {
                "id": name,
                "role": "predictor",
                "validation_mae": error,
                "weight": result["weights"].get(name, 0),
            }
            for name, error in result["validation_mae"].items()
            if name != "weighted_ensemble"
        ]
    if capability == "image_signature":
        provenance["revision"] = "1-pillow-" + provenance["packages"]["pillow"]
        result.update(
            representation_id="luminance-difference:horizontal-9x8-v1",
            modality="image",
            processing="exif_grayscale_lanczos_9x8_horizontal",
        )
    if capability in ("embed_image", "embed_visual_query"):
        result["representation_id"] = visual_representation(
            provenance["source"], provenance["revision"]
        )
        result["modality"] = "image" if capability == "embed_image" else "text"
        result["processing"] = (
            "clip_center_crop_224" if capability == "embed_image" else "clip_text_tokenized"
        )
    if capability == "embed_acoustic":
        from . import acoustics

        if acoustic_provider:
            representation = acoustics.encoder_representation(provenance)
            processing = acoustics.ENCODER_PROCESSING
            note = "Mean speech encoder states for acoustic similarity. No transcript or verified event label."
        else:
            provenance["revision"] = acoustics.REVISION
            representation = acoustics.REPRESENTATION
            processing = acoustics.PROCESSING
            note = "Acoustic texture similarity for short segments. Semantic labels require external evidence."
        if req.inputs.acoustic_segment_ms:
            provenance["acoustic_segment_ms"] = req.inputs.acoustic_segment_ms
            provenance["acoustic_gap_policy"] = req.inputs.acoustic_gap_policy
        result.update(
            representation_id=representation,
            modality="audio",
            processing=processing,
            limitations=[note],
        )
        if req.inputs.acoustic_gap_policy == "report":
            result["unavailable_segments"] = sum(
                "unavailable" in window for window in result["vector_windows"]
            )
            result["limitations"].append(
                "No vector for windows with no usable descriptor. This does not establish absence of speech."
            )
    if capability == "analyze_video" and req.inputs.video_embeddings:
        component = provenance.get("components", {}).get("embed_image")
        if component and any("vector" in event for event in result["events"]):
            result["frame_representation"] = {
                "representation_id": visual_representation(
                    candidate(component["id"])["source"], component["revision"]
                ),
                "revision": component["revision"],
                "dimension": 512,
            }
            result["frame_processing"] = "video_probe_thumbnail_clip_center_crop_224"
    if capability in ("embed", "embed_code"):
        result["representation_id"] = representation
    # Cooperative scoring returns similarities for two roles. Only a
    # materialized vector batch has a single encoding route.
    if capability in ("embed", "embed_code") and "vectors" in result:
        result["modality"] = "code" if capability == "embed_code" else "text"
        result["processing"] = (
            "jina_code_masked_mean"
            if capability == "embed_code"
            else "paraphrase_symmetric"
            if job.get("symmetric_embedding")
            else f"e5_{result['role']}_prefix"
        )
        if options.get("pool_fragments"):
            result["processing"] += "_bisect_masked_mean"
    return {
        "capability": capability,
        "provenance": provenance,
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "timings": payload.get("timings", {}),
        "peak_tree_rss_kib": max(peak, payload.get("peak_worker_rss_kib", 0)),
        "peak_worker_rss_kib": payload.get("peak_worker_rss_kib"),
        "result": result,
    }


def visual_representation(source, revision):
    return f"{source}@{revision}:clip-int8-l2-v1"


def execute(req: Request, *, diagnostics: bool = False, cancelled=None) -> dict:
    from .daily import dispatch

    return dispatch(req, diagnostics=diagnostics, cancelled=cancelled)


def preview(req: Request) -> dict:
    return execute(req.model_copy(update={"preview": True}))


def video_file(
    path, language="multilingual", query=None, seconds=180, diagnostics=False
):
    """CLI only. Never accept filesystem paths in a consumer request."""
    ext = path.suffix.lower().lstrip(".")
    if ext not in {"mp4", "mov", "mkv", "webm"} or not path.is_file():
        raise PoolError("invalid_input", "Expected a local video file")
    req = Request(
        capabilities=["analyze_video"],
        language=language,
        inputs={"query": query, "video_seconds": seconds},
    )
    from .daily import dispatch

    return dispatch(req, path=path, diagnostics=diagnostics)


def page_file(path, page=1, language="multilingual", diagnostics=False):
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise PoolError("invalid_input", "Expected a local PDF")
    req = Request(
        capabilities=["read_page"],
        language=language,
        inputs={"page": page},
    )
    from .daily import dispatch

    return dispatch(req, path=path, diagnostics=diagnostics)
