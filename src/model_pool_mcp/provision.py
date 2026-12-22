"""Explicit, revision-pinned provisioning with whole-profile disk admission."""
import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.request
from pathlib import Path
from .catalog import candidate, catalog, installed, root
from .contracts import PoolError

GIB = 1024**3
CORE = ("nli-minilm", "e5-small", "mmarco-minilm")
PROFILES = {
    "core": CORE,
    "documents": ("docling-heron", "docling-tableformer", "tesseract-fast", "gliner-multi"),
    "code": ("jina-code",),
    "vision": ("clip-int8","yolos-int8"),
    "audio": ("whisper-base",),
}

def expand(ids):
    result = []
    def add(mid):
        m = candidate(mid)
        for dependency in m.get("requires", []):
            add(dependency)
        if mid not in result:
            result.append(mid)
    for name in ids:
        for mid in ([m["id"] for m in catalog() if m["installable"]] if name == "full" else PROFILES.get(name, (name,))):
            add(mid)
    return result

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
    checks = {name: digest(base / name) == record.get("sha256", {}).get(name) for name in model["files"]}
    return {"model": model_id, "revision": record["revision"], "checks": checks,
            "status": "ok" if all(checks.values()) else "error"}

def prepare_cache():
    home = _storage()
    # Do NOT change HF_HOME: saved authentication remains available.
    for name, folder in {"HF_HUB_CACHE": "hub", "HF_XET_CACHE": "xet", "TMPDIR": "tmp"}.items():
        target = home / "cache" / folder
        target.mkdir(parents=True, exist_ok=True)
        if target.resolve().stat().st_dev != home.stat().st_dev:
            raise PoolError("storage_mismatch", f"{name} must be on selected filesystem")
        os.environ[name] = str(target)
    os.environ["HF_HUB_DISABLE_XET"] = "1"  # avoid unbounded chunk cache

def github_json(url):
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "model-pool-mcp"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)

def metadata(model, revision=None):
    if revision and not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise PoolError("invalid_revision", "Use a full immutable commit SHA")
    if model.get("source_type") == "github":
        repo = model["source"]
        info = github_json(f"https://api.github.com/repos/{repo}/commits/{revision or 'main'}")
        resolved = info["sha"]
        tree = github_json(f"https://api.github.com/repos/{repo}/git/trees/{info['commit']['tree']['sha']}?recursive=1")
        if tree.get("truncated"):
            raise PoolError("metadata_unavailable", "Publisher file tree is truncated")
        sizes = {item["path"]: item.get("size") for item in tree["tree"] if item["type"] == "blob"}
    else:
        try:
            from huggingface_hub import HfApi, get_token
        except ImportError as exc:
            raise PoolError("dependency_missing", "Install the [install] extra") from exc
        api = HfApi()
        token = get_token() or False
        info = api.model_info(model["source"], revision=revision or "main", token=token, files_metadata=True)
        resolved = info.sha
        sizes = {item.rfilename: item.size for item in (info.siblings or [])}
    if not resolved or not re.fullmatch(r"[a-f0-9]{40}", resolved) or (revision and resolved != revision):
        raise PoolError("revision_unresolved", "Could not resolve requested immutable revision")
    missing = [name for name in model["files"] if name not in sizes]
    if missing:
        raise PoolError("missing_artifact", f"{model['id']}: publisher missing {', '.join(missing)}")
    if any(not isinstance(sizes[name], int) or sizes[name] < 1 for name in model["files"]):
        raise PoolError("metadata_unavailable", f"{model['id']}: exact artifact sizes unavailable; no download started")
    return {"revision": resolved, "sizes": {name: sizes[name] for name in model["files"]}}

def _storage():
    home = root().resolve()
    home.mkdir(parents=True, exist_ok=True)
    models = home / "models"
    models.mkdir(exist_ok=True)
    if models.resolve().stat().st_dev != home.stat().st_dev:
        raise PoolError("storage_mismatch", "Models directory is not on selected filesystem")
    return home

def check_space(plans):
    home = _storage()
    pending = sum(sum(p["sizes"].values()) for p in plans if not p.get("installed"))
    # Whole-profile final bytes + one full-copy allowance for staging/cache,
    # plus a fixed reserve; deliberately conservative, not a quota.
    reserve = GIB if pending else 0
    required = 2 * pending + reserve
    free = shutil.disk_usage(home).free
    mount = home
    while mount.parent != mount and mount.parent.stat().st_dev == mount.stat().st_dev:
        mount = mount.parent
    return {"path": str(home), "filesystem_mount": str(mount), "device": home.stat().st_dev,
            "free_bytes": free, "download_bytes": pending, "required_bytes": required,
            "reserve_bytes": reserve, "status": "ok" if free >= required else "error"}

def plan_install(ids, revision=None):
    prepare_cache()
    names = expand(ids)
    if revision and len(names) != 1:
        raise PoolError("invalid_revision", "--revision requires exactly one artifact without dependencies")
    plans = []
    for mid in names:
        model = candidate(mid)
        if not model["installable"]:
            raise PoolError("research_only", f"{mid} has no provisioning adapter")
        old = installed(model)
        if old:
            if revision and old["revision"] != revision:
                raise PoolError("already_installed", "Existing immutable installation; manage upgrades separately")
            plans.append({"id": mid, "installed": True, "revision": old["revision"], "sizes": {}})
        else:
            if (root() / "models" / mid).exists():
                raise PoolError("invalid_installation", f"{mid}: incomplete installation; inspect manually")
            plans.append({"id": mid, "installed": False, **metadata(model, revision)})
    return {"models": plans, "storage": check_space(plans)}

def _download(model, plan, snap):
    if model.get("source_type") == "github":
        for name, size in plan["sizes"].items():
            target = snap / name
            target.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://raw.githubusercontent.com/{model['source']}/{plan['revision']}/{name}"
            with urllib.request.urlopen(url, timeout=120) as reply, target.open("wb") as stream:
                remaining = size
                while remaining:
                    chunk = reply.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    stream.write(chunk)
                    remaining -= len(chunk)
                if remaining or reply.read(1):
                    raise PoolError("artifact_size_mismatch", f"{model['id']}: {name}")
    else:
        from huggingface_hub import snapshot_download, get_token
        snapshot_download(repo_id=model["source"], revision=plan["revision"], local_dir=snap,
                          allow_patterns=model["files"], token=get_token() or False)

def install_many(ids, revision=None):
    plan = plan_install(ids, revision)
    if plan["storage"]["status"] != "ok":
        s = plan["storage"]
        raise PoolError("insufficient_disk", f"{s['path']}: need {s['required_bytes']} bytes, have {s['free_bytes']}; no weights downloaded")
    parent = root() / "models"
    results = {}
    pending = plan["models"]
    for i, item in enumerate(pending):
        mid = item["id"]
        model = candidate(mid)
        if item["installed"]:
            results[mid] = installed(model)
            continue
        if check_space(pending[i:])["status"] != "ok":
            raise PoolError("insufficient_disk", f"Free space changed before {mid}; stopped safely")
        target = parent / mid
        temp = Path(tempfile.mkdtemp(prefix=f".{mid}-", dir=parent))
        try:
            snap = temp / "snapshot"
            snap.mkdir()
            _download(model, item, snap)
            for name, size in item["sizes"].items():
                file = snap / name
                if not file.is_file() or file.stat().st_size != size:
                    raise PoolError("artifact_size_mismatch", f"{mid}: missing or wrong size: {name}")
            record = {"source": model["source"], "revision": item["revision"], "engine": model["engine"],
                      "files": model["files"], "sha256": {name: digest(snap / name) for name in model["files"]}}
            (temp / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
            temp.rename(target)
            results[mid] = record
        finally:
            if temp.exists():
                shutil.rmtree(temp)
    return results

def install(model_id, revision=None):
    return install_many([model_id], revision)[model_id]
