import json
import os
import re
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

from .contracts import PoolError
from .registry import external_entries

EXTERNAL_ROOTS = tuple(map(Path, ("/mnt", "/media", "/run/media")))


def root() -> Path:
    configured = os.environ.get("MODEL_POOL_HOME")
    path = Path(configured or Path.home() / ".local/share/model-pool-mcp").expanduser()
    if configured and not path.is_dir():
        raise PoolError(
            "invalid_storage",
            "Selected MODEL_POOL_HOME is not available; mount/create it explicitly",
        )
    resolved = path.resolve()
    if any(
        path.absolute().is_relative_to(prefix) for prefix in EXTERNAL_ROOTS
    ) and not any(resolved.is_relative_to(prefix) for prefix in EXTERNAL_ROOTS):
        raise PoolError(
            "invalid_storage", "External store resolves outside mount roots"
        )
    for prefix in EXTERNAL_ROOTS:
        if resolved.is_relative_to(prefix) and not any(
            x.is_mount()
            for x in (resolved, *resolved.parents)
            if x != prefix and x.is_relative_to(prefix)
        ):
            raise PoolError("invalid_storage", "External filesystem is not mounted")
    return resolved


def _entries():
    data = json.loads(files("model_pool_mcp").joinpath("catalog.json").read_text())
    if data["schema_version"] != 1:
        raise RuntimeError("Unsupported catalog schema")
    return [*data["models"], *external_entries()]


def catalog_ids():
    """Include inactive research IDs so denying them never requires opting in."""
    return {entry["id"] for entry in _entries()}


def catalog() -> list[dict]:
    return [
        model
        for model in _entries()
        if not model.get("opt_in_env") or os.getenv(model["opt_in_env"]) == "1"
    ]


def candidate(model_id: str) -> dict:
    for model in catalog():
        if model["id"] == model_id:
            return model
    raise PoolError("unknown_model", "Unknown catalog model")


def dependency_order(model, by_id):
    """Expand a catalog entry once per artifact, leaves first, without recursion."""
    resolved = {}
    active = set()
    stack = [(model["id"], False)]
    while stack:
        name, closing = stack.pop()
        if closing:
            active.remove(name)
            resolved[name] = by_id[name]
        elif name not in resolved:
            if name in active:
                raise PoolError("invalid_config", "Cyclic provider dependency")
            if name not in by_id:
                raise PoolError("unknown_model", "Unknown catalog model")
            active.add(name)
            stack.append((name, True))
            stack.extend(
                (dep, False) for dep in reversed(by_id[name].get("requires", ()))
            )
    del resolved[model["id"]]
    return resolved


def usable_dependencies(model, by_id, available):
    """An incomplete branch must not mask another eligible specialist."""
    try:
        deps = dependency_order(model, by_id)
    except PoolError:
        return None
    if any(
        not dep["installable"] or dep["status"] == "disabled" or not available(dep)
        for dep in deps.values()
    ):
        return None
    return list(deps)


def installed(model: dict) -> dict | None:
    base = root() / "models" / model["id"]
    try:
        manifest = base / "manifest.json"
        if model.get("external_representation") and manifest.resolve() != manifest:
            return None
        lock = json.loads(manifest.read_text())
        if (
            lock["source"] != model["source"]
            or lock["engine"] != model["engine"]
            or not re.fullmatch(r"[a-f0-9]{40}", lock["revision"])
            or lock["files"] != model["files"]
            or not isinstance(lock.get("sha256", {}), dict)
            or any(
                lock.get("sha256", {}).get(name) != entry[1]
                for name, entry in model.get("pinned_files", {}).items()
            )
            or (
                model.get("pinned_revision")
                and lock["revision"] != model["pinned_revision"]
            )
        ):
            return None
        if not all((base / "snapshot" / name).is_file() for name in model["files"]):
            return None
        if model.get("external_representation") and any(
            (path := base / "snapshot" / name).resolve() != path
            or path.stat().st_size != model["pinned_files"][name][0]
            for name in model["files"]
        ):
            return None
        return lock
    except (OSError, KeyError, TypeError, ValueError):
        return None


FORMATS = {
    "ocr": ["png", "jpeg", "jpg", "tiff"],
    "analyze_document": ["pdf", "docx", "xlsx", "pptx"],
    "transcribe": [
        "wav",
        "mp3",
        "ogg",
        "m4a",
        "flac",
        "mp4",
        "mkv",
        "webm",
        "mov",
        "oga",
    ],
}


def status() -> list[dict]:
    return [
        {
            **model,
            "installed": bool(installed(model)),
            "formats": {
                cap: FORMATS.get(
                    "ocr" if cap in ("detect_objects", "embed_image") else cap, ["text"]
                )
                for cap in model["capabilities"]
            },
            "profiles": [
                card for card in _profiles().values() if card["id"] == model["id"]
            ],
            "revision": (installed(model) or {}).get("revision"),
        }
        for model in catalog()
    ]


def profile(model, capability, language, revision):
    """Match measured results to the tested revision only."""
    return _profiles().get(
        (model["id"], revision, capability, language),
        {
            # A new revision cannot inherit qualification from another revision.
            "status": "disabled" if model["status"] == "disabled" else "experimental",
            "quality": None,
            "latency_ms": None,
            "peak_kib": None,
            "samples": 0,
        },
    )


@lru_cache(maxsize=1)
def _profiles():
    rows = json.loads(files("model_pool_mcp").joinpath("profiles.json").read_text())
    return {(r["id"], r["revision"], r["task"], r["language"]): r for r in rows}
