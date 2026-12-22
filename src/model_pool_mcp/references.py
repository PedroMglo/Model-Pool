"""Local Linux file grants. Only CLI callers may mint a capability."""

import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .contracts import PoolError
from .policy import consumer_scope


def _registry():
    runtime = Path(f"/run/user/{os.getuid()}")
    base = Path(
        os.getenv("XDG_RUNTIME_DIR")
        or (runtime if runtime.is_dir() else tempfile.gettempdir())
    )
    path = base / f"model-pool-grants-{os.getuid()}"
    scope = consumer_scope()
    if scope:
        path = base / f"{path.name}-{scope}"
    path.mkdir(mode=0o700, exist_ok=True)
    s = path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise PoolError("invalid_storage", "Private grant directory required")
    return path


def _record(token):
    if not re.fullmatch(r"local:[0-9a-f]{64}", token):
        raise PoolError("invalid_reference", "Expected an opaque local reference")
    return _registry() / hashlib.sha256(token.encode()).hexdigest()


def _identity(fd):
    s = os.fstat(fd)
    if not stat.S_ISREG(s.st_mode) or not s.st_size:
        raise PoolError("invalid_input", "Select one nonempty regular file")
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def _open(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise PoolError("invalid_input", "Expected a regular file")
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def grant(path, ttl=300):
    if not 1 <= ttl <= 3600:
        raise PoolError("invalid_ttl", "TTL must be 1–3600 seconds")
    path = Path(path).absolute()
    token = "local:" + secrets.token_hex(32)
    expires = time.time() + ttl
    with _open(path) as stream:
        data = {
            "path": str(path),
            "identity": _identity(stream.fileno()),
            "expires": expires,
        }
    record = _record(token)
    for old in record.parent.iterdir():
        if (
            re.fullmatch("[0-9a-f]{64}", old.name)
            and old.stat().st_mtime < time.time() - 3600
        ):
            old.unlink(missing_ok=True)
    with os.fdopen(
        os.open(record, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as out:
        json.dump(data, out)
    return {"file_ref": token, "expires_at": expires}


def revoke(token):
    _record(token).unlink(missing_ok=True)
    return {"status": "revoked"}


def _lookup(token):
    record = _record(token)
    try:
        data = json.loads(record.read_text())
        if data["expires"] > time.time():
            return data
        record.unlink(missing_ok=True)
    except (OSError, KeyError, ValueError):
        pass
    raise PoolError("invalid_reference", "Expired or revoked grant")


def recheck_grant(token, stream):
    if _lookup(token)["identity"] != _identity(stream.fileno()):
        raise PoolError("invalid_reference", "File changed")


@contextmanager
def selected(path=None, token=None):
    if not token and path is None:
        yield None, None
        return
    if token and path is not None:
        raise PoolError("invalid_input", "Choose one file")
    data = _lookup(token) if token else None
    path = Path(data["path"] if data else path)
    with _open(path) as stream:
        identity = _identity(stream.fileno())
        if data and identity != data["identity"]:
            raise PoolError("invalid_reference", "File changed")
        try:
            yield stream, path.suffix.lower().lstrip(".")
        finally:
            # A source-dependent failure can also reveal information after revocation.
            if token:
                _lookup(token)
            if _identity(stream.fileno()) != identity:
                raise PoolError("invalid_reference", "File changed during processing")
