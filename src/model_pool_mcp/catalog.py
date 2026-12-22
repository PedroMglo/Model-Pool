import json
import os
import re
from importlib.resources import files
from pathlib import Path
from .contracts import PoolError

def root() -> Path:
    configured = os.environ.get("MODEL_POOL_HOME")
    path = Path(configured or Path.home() / ".local/share/model-pool-mcp").expanduser()
    if configured and not path.is_dir():
        raise PoolError("invalid_storage", "Selected MODEL_POOL_HOME is not available; mount/create it explicitly")
    resolved = path.resolve()
    for prefix in map(Path, ("/mnt", "/media", "/run/media")):
        if resolved.is_relative_to(prefix):
            if not any(x.is_mount() for x in (resolved,*resolved.parents)
                       if x != prefix and x.is_relative_to(prefix)):
                raise PoolError("invalid_storage", "External filesystem is not mounted")
    return resolved

def catalog() -> list[dict]:
    data = json.loads(files("model_pool_mcp").joinpath("catalog.json").read_text())
    if data["schema_version"] != 1:
        raise RuntimeError("Unsupported catalog schema")
    return data["models"]

def candidate(model_id: str) -> dict:
    for model in catalog():
        if model["id"] == model_id:
            return model
    raise PoolError("unknown_model", "Unknown catalog model")

def installed(model: dict) -> dict | None:
    base = root() / "models" / model["id"]
    try:
        lock = json.loads((base / "manifest.json").read_text())
        if (lock["source"] != model["source"] or lock["engine"] != model["engine"]
                or not re.fullmatch(r"[a-f0-9]{40}", lock["revision"])
                or lock["files"] != model["files"]):
            return None
        if not all((base / "snapshot" / name).is_file() for name in model["files"]):
            return None
        return lock
    except (OSError, KeyError, TypeError, ValueError):
        return None

def status() -> list[dict]:
    return [{**model, "installed": bool(installed(model)),
             "revision": (installed(model) or {}).get("revision")} for model in catalog()]
