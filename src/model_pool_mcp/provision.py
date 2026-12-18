"""Only the explicit admin install command uses the network."""
import json
import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from .catalog import candidate, installed, root
from .contracts import PoolError

def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()

def verify_artifacts(model_id: str) -> dict:
    model = candidate(model_id)
    record = installed(model)
    if not record:
        raise PoolError("model_unavailable", "No complete installation")
    base = root() / "models" / model_id / "snapshot"
    checks = {name: digest(base / name) == record.get("sha256", {}).get(name)
              for name in model["files"]}
    return {"model": model_id, "revision": record["revision"], "checks": checks,
            "status": "ok" if all(checks.values()) else "error"}

def install(model_id: str, revision: str | None = None) -> dict:
    model = candidate(model_id)
    if not model["installable"]:
        raise PoolError("research_only", "No validated provisioning adapter for this model")
    previous = installed(model)
    if previous:
        if revision and revision != previous["revision"]:
            raise PoolError("already_installed", "Existing immutable installation; manage upgrades separately")
        return previous
    parent = root() / "models"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / model_id
    if target.exists():
        raise PoolError("invalid_installation", "Existing installation is incomplete; inspect it manually")
    try:
        from huggingface_hub import HfApi, snapshot_download, get_token
    except ImportError as exc:
        raise PoolError("dependency_missing", "Install the [install] extra") from exc
    if revision and not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise PoolError("invalid_revision", "Use a full immutable commit SHA")
    # Explicitly honor an existing HF login or HF_TOKEN; public downloads
    # still work anonymously when no credential is configured.
    token = get_token() or False
    api = HfApi()
    resolved = api.model_info(model["source"], revision=revision or "main", token=token).sha
    if not resolved or not re.fullmatch(r"[a-f0-9]{40}", resolved):
        raise PoolError("revision_unresolved", "Could not resolve immutable source revision")
    if revision and revision != resolved:
        raise PoolError("revision_mismatch", "Source revision mismatch")
    # Validate the exact pinned revision before downloading large weights.
    remote_files = set(api.list_repo_files(model["source"], revision=resolved, token=token))
    missing = sorted(set(model["files"]) - remote_files)
    if missing:
        raise PoolError("missing_artifact", f"{model_id}: publisher revision {resolved} is missing {', '.join(missing)}")
    temp = Path(tempfile.mkdtemp(prefix=f".{model_id}-", dir=parent))
    try:
        snap = temp / "snapshot"
        snapshot_download(repo_id=model["source"], revision=resolved, local_dir=snap,
                          allow_patterns=model["files"], token=token)
        missing = [name for name in model["files"] if not (snap / name).is_file()]
        if missing:
            raise PoolError("missing_artifact", f"{model_id}: download missing {', '.join(missing)}")
        record = {"source": model["source"], "revision": resolved, "engine": model["engine"],
                  "files": model["files"], "sha256": {name: digest(snap / name) for name in model["files"]}}
        (temp / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
        # No replacement of existing installations.
        temp.rename(target)
        return record
    finally:
        if temp.exists():
            shutil.rmtree(temp)
