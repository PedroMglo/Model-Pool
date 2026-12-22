"""Reassemble local CPU wheels from a private snapshot of trusted uv caches.

Run using the installed reference environment. Validate the original wheel RECORD,
match its contents to that environment and emit a hash-pinned local wheelhouse.
Reassembled archives differ from publisher archives and are for local trials only.
"""

import base64
import csv
import hashlib
import json
import re
import sys
from importlib.metadata import distribution
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from check import digest, require


def matched(source, name, version):
    dist = distribution(name)
    require(dist.version == version, "Installed version mismatch")
    hashes = {
        str(f): f.hash.value for f in dist.files if f.hash and f.hash.mode == "sha256"
    }
    for link in sorted(
        (source / "wheels-v6").glob("**/" + name + "/" + version + "-*")
    ):
        if not link.is_symlink():
            continue
        root = link.resolve(strict=True)
        require(root.parent == (source / "archive-v0").resolve(), "Archive path")
        (record,) = root.glob("*.dist-info/RECORD")
        with record.open() as stream:
            rows = list(csv.reader(stream))
        if all(
            (path == record.relative_to(root).as_posix() and not sha)
            or (
                sha.startswith("sha256=")
                and (hashes.get(path) == sha[7:] or ".data/" in path)
            )
            for path, sha, _ in rows
        ):
            return root, record, rows
    raise ValueError(f"No compatible files for {name}")


def assemble(root, record, rows, target, name, version):
    metadata = (record.parent / "WHEEL").read_text().splitlines()
    tags = [
        s[5:]
        for s in metadata
        if s.startswith("Tag: ") and not s.startswith("Tag: py2-")
    ]
    require(tags and re.fullmatch(r"[a-z0-9_]+-[a-z0-9_]+-[a-z0-9_]+", tags[0]), "Tag")
    wheel = target / (name.replace("-", "_") + "-" + version + "-" + tags[0] + ".whl")
    seen = set()
    with ZipFile(wheel, "x") as archive:
        for path, sha, size in rows:
            src = root / path
            require(
                src.resolve(strict=True) == src
                and src.is_relative_to(root)
                and path not in seen
                and not Path(path).is_absolute(),
                "Path",
            )
            seen.add(path)
            if src != record:
                require(
                    sha.startswith("sha256=") and src.stat().st_size == int(size),
                    "Size",
                )
            info = ZipInfo(path)
            info.external_attr = (
                0o100755 if src.stat().st_mode & 0o111 else 0o100644
            ) << 16
            h = hashlib.sha256()
            with src.open("rb") as stream, archive.open(info, "w") as out:
                while data := stream.read(1024**2):
                    h.update(data)
                    out.write(data)
            if src != record:
                actual = base64.urlsafe_b64encode(h.digest()).decode().rstrip("=")
                require(sha == "sha256=" + actual, "File hash")
    require(record.relative_to(root).as_posix() in seen, "Missing RECORD")
    return wheel


def build(folder):
    folder = folder.resolve(strict=True)
    wheels = folder / "bundle"
    wheels.mkdir(mode=0o700)
    entries = []
    for line in (folder / "requirements.txt").read_text().splitlines():
        require(re.fullmatch(r"[a-z0-9_-]+==[A-Za-z0-9.+-]+", line), "Unpinned package")
        name, version = line.split("==")
        wheel = assemble(
            *matched(folder / "cache", name, version), wheels, name, version
        )
        entries.append(f"{line} --hash=sha256:{digest(wheel)}")
        print(name, file=sys.stderr, flush=True)
    out = folder / "offline.txt"
    out.write_text("\n".join(entries) + "\n")
    print(
        json.dumps(
            {
                "requirements": digest(out),
                "artifacts": len(entries),
                "adapter": digest(Path(__file__)),
            }
        )
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
