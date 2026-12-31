"""Admission limits and local, administrator-approved reproducibility receipts."""

import hashlib
import json
import os
import re
import sys
import time
from importlib.metadata import distributions
from pathlib import Path

from . import __version__
from .catalog import candidate, catalog, catalog_ids, installed, root
from .contracts import Policy, PoolError
from .registry import external_entries


def consumer_scope():
    """Local launch configuration, never a caller-supplied identity."""
    name = os.getenv("MODEL_POOL_CONSUMER")
    if name is None:
        return None
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", name):
        raise PoolError("invalid_config", "Invalid consumer scope")
    return hashlib.sha256(name.encode()).hexdigest()


def excluded_models():
    """Operator restrictions apply even to implicit components and fallback models."""
    configured = os.getenv("MODEL_POOL_EXCLUDE_MODELS")
    if not configured:
        return []
    names = list(dict.fromkeys(item.strip() for item in configured.split(",")))
    if not set(names) <= catalog_ids():
        raise PoolError("invalid_config", "Invalid model exclusions")
    return names


def quality_floor(*levels):
    order = ("experimental", "qualified", "preferred")
    floors = [os.getenv("MODEL_POOL_MIN_QUALITY", "experimental"), *levels]
    if any(value not in order for value in floors):
        raise PoolError("invalid_config", "Unknown qualification threshold")
    return max(floors, key=order.index)


def provider_floor(capability, language, *levels):
    key = f"MODEL_POOL_MIN_{capability.upper()}_{language.upper()}"
    return quality_floor(os.getenv(key, "experimental"), *levels)


def admitted_policy(requested):
    """Consumer input can only tighten the local process policy."""
    from .service import get_int

    consumer_scope()
    limit = get_int("MODEL_POOL_MAX_STEPS", 64, 1, 64)
    exclusions = os.getenv("MODEL_POOL_EXCLUDE")
    minimum = quality_floor(requested.minimum_quality)
    # Keep launch restrictions outside the bounded list supplied by the caller.
    # Validate here even for operations that will never resolve a provider.
    excluded_models()
    risk = os.getenv("MODEL_POOL_MIN_RISK", "standard")
    if risk not in ("standard", "critical"):
        raise PoolError("invalid_config", "Invalid minimum risk")
    if (
        exclusions is None
        and limit == 64
        and risk == "standard"
        and minimum == requested.minimum_quality
    ):
        return requested
    blocked = [name.strip() for name in exclusions.split(",")] if exclusions else []
    try:
        return Policy(
            **{
                **requested.model_dump(),
                "minimum_quality": minimum,
                "exclude": list(dict.fromkeys([*requested.exclude, *blocked])),
                "max_steps": min(requested.max_steps, limit),
                "risk": "critical" if risk == "critical" else requested.risk,
            }
        )
    except ValueError:
        raise PoolError("invalid_config", "Invalid consumer exclusions") from None


def admitted_request(req):
    policy = admitted_policy(req.policy)
    return req if policy is req.policy else req.model_copy(update={"policy": policy})


def admission_limits():
    policy = admitted_policy(Policy())
    return {
        **limits(policy),
        "minimum_risk": policy.risk,
        "minimum_quality": policy.minimum_quality,
        "exclude_models": excluded_models(),
        "exclude": policy.exclude,
    }


def fingerprint():
    package = Path(__file__).parent
    receipt = {
        "version": __version__,
        "policy": 1,
        "python": sys.version,
        "packages": sorted((d.name or "", d.version) for d in distributions()),
        "files": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in package.iterdir()
            if path.suffix in {".py", ".json"}
        },
        "artifacts": {
            m["id"]: {"revision": record["revision"], "sha256": record.get("sha256")}
            if (record := installed(m))
            else None
            for m in catalog()
        },
        "external_registry": external_entries(),
        "settings": {
            key: value
            for key, value in os.environ.items()
            if key.startswith("MODEL_POOL_MIN_")
            or key
            in {
                "MODEL_POOL_THREADS",
                "OMP_THREAD_LIMIT",
                "MODEL_POOL_MAX_ESTIMATED_MIB",
                "MODEL_POOL_TIMEOUT_SECONDS",
                "MODEL_POOL_REQUEST_SECONDS",
                "MODEL_POOL_RESERVE_MIB",
                "MODEL_POOL_CONSUMER",
                "MODEL_POOL_EXCLUDE",
                "MODEL_POOL_EXCLUDE_MODELS",
                "MODEL_POOL_MAX_STEPS",
                "MODEL_POOL_WAIT_MS",
                "MODEL_POOL_QUEUE_MS",
                "MODEL_POOL_QUEUE_PER_CONSUMER",
                "MODEL_POOL_NATIVE_SLOT",
                "MODEL_POOL_SESSION_TIMING",
            }
        },
    }
    return hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()


def verify_models(names, *, deadline=None, cancelled=None):
    """Recheck bytes in the trusted local store before a pinned worker starts."""
    from .provision import verify_artifacts

    def check():
        if cancelled is not None and cancelled.is_set():
            raise PoolError("cancelled", "Request cancelled")
        if deadline is not None and time.monotonic() >= deadline:
            raise PoolError("timeout", "Deadline during artifact verification")

    checked = set()
    pending = list(names)
    while pending:
        name = pending.pop()
        if name in checked:
            continue
        check()
        try:
            result = verify_artifacts(name, check=check)
            pending.extend(candidate(name).get("requires", []))
        except (OSError, PoolError) as exc:
            if isinstance(exc, PoolError) and exc.code in ("cancelled", "timeout"):
                raise
            raise PoolError("profile_mismatch", "Missing model files") from None
        if result["status"] != "ok":
            raise PoolError("profile_mismatch", "Model file verification failed")
        checked.add(name)
    return sorted(checked)


def freeze():
    admitted_policy(Policy())
    pin = fingerprint()
    verify_models(m["id"] for m in catalog() if installed(m))
    if fingerprint() != pin:
        raise PoolError("profile_mismatch", "Environment changed during freeze")
    folder = root() / "profiles"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / pin
    if path.exists():
        if not path.is_file() or path.read_text() != pin:
            raise PoolError("profile_mismatch", "Invalid local approval")
    else:
        with path.open("x") as stream:
            stream.write(pin)
    return {"profile": "reproducible", "fingerprint": pin}


def check_profile(policy):
    if policy.profile == "reproducible":
        pin = policy.fingerprint
        path = root() / "profiles" / pin
        if not path.is_file() or path.read_text() != pin or fingerprint() != pin:
            raise PoolError("profile_mismatch", "Missing or changed execution profile")


def limits(policy):
    from .service import get_int

    wait = get_int("MODEL_POOL_WAIT_MS", 0, 0, 1000)
    queue = get_int("MODEL_POOL_QUEUE_MS", 0, 0, 20000)
    if queue and wait:
        raise PoolError("invalid_config", "Select one admission wait policy")
    per_consumer = bool(get_int("MODEL_POOL_QUEUE_PER_CONSUMER", 0, 0, 1))
    if per_consumer and (not queue or not consumer_scope()):
        raise PoolError("invalid_config", "Consumer ordering needs a name and queue")
    return {
        "budget_seconds": min(
            policy.max_seconds, get_int("MODEL_POOL_REQUEST_SECONDS", 420, 1, 1200)
        ),
        "budget_mib": min(
            policy.max_mib, get_int("MODEL_POOL_MAX_ESTIMATED_MIB", 6000, 256, 65536)
        ),
        # A worker must not advertise more threads to a library than the
        # inherited OpenMP runtime can actually provide.
        "threads": min(
            policy.max_threads,
            get_int("MODEL_POOL_THREADS", 2, 1, 16),
            get_int("OMP_THREAD_LIMIT", 16, 1, 2**31 - 1),
        ),
        "vram_mib": 0,
        "wait_ms": wait,
        "queue_ms": queue,
        "queue_per_consumer": per_consumer,
        "native_slot": bool(get_int("MODEL_POOL_NATIVE_SLOT", 0, 0, 1)),
        "max_steps": policy.max_steps,
    }
