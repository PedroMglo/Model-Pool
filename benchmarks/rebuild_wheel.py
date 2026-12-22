"""Rebuild twice offline and compare the payload with a tested development wheel."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from offline_trial import PINS, ROOT, WHEEL

EPOCH = "1797638400"  # 2026-12-19 00:00 UTC, fixed for this development snapshot.


def payload(wheel):
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and names, "Duplicate or empty wheel")
        contents = {k: hashlib.sha256(archive.read(k)).hexdigest() for k in names}
    return contents


def build(python, folder, seed):
    source = folder / "source"
    source.mkdir(parents=True)
    shutil.copyfile(ROOT / "pyproject.toml", source / "pyproject.toml")
    shutil.copytree(
        ROOT / "src/model_pool_mcp",
        source / "src/model_pool_mcp",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    config = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "HOME")}
    config.update(
        PYTHONHASHSEED=str(seed),
        SOURCE_DATE_EPOCH=EPOCH,
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        UV_CACHE_DIR=str(folder / "cache"),
    )
    subprocess.run(
        [
            "uv",
            "build",
            "--wheel",
            "--python",
            python,
            "--no-build-isolation",
            "--out-dir",
            folder / "dist",
            source,
        ],
        env=config,
        cwd=source,
        capture_output=True,
        check=True,
        timeout=120,
    )
    return folder / "dist" / WHEEL


def run(folder, report, output):
    verify()
    isolation = network()
    folder = folder.resolve(strict=True)
    output = output.resolve()
    for path in (folder, output):
        require(path.is_relative_to(ROOT / "artifacts"), "Project paths required")
    info = json.loads(report.read_text())["installation"]
    original = folder / "wheels" / WHEEL
    require(
        digest(PINS) == info["pins"]
        and digest(original) == info["candidate"]["wheel"]
        and info["baseline"] == info["rollback"]
        and info["offline"],
        "Untested installation",
    )
    python = folder / "env/bin/python"
    version = subprocess.run(
        [
            python,
            "-I",
            "-c",
            "import sys,importlib.metadata as m; print(sys.version.split()[0],m.version('setuptools'))",
        ],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.split()
    require(
        any(
            k.startswith(f"setuptools=={version[1]} ")
            for k in PINS.read_text().splitlines()
        ),
        "Build backend",
    )
    expected = payload(original)
    seeds = [1, 877]
    with tempfile.TemporaryDirectory(dir=ROOT / "artifacts/benchmarks") as td:
        copies = [build(python, Path(td) / str(seed), seed) for seed in seeds]
        hashes = [digest(k) for k in copies]
        require(
            len(set(hashes)) == 1 and all(payload(k) == expected for k in copies),
            "Build mismatch",
        )
        require(network() == isolation, "Isolation")
        output.mkdir()
        shutil.copyfile(copies[0], output / WHEEL)
        require(digest(output / WHEEL) == hashes[0], "Copy")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("offline_trial.py", "disconnected_trial.py", "check.py")
        },
        "installation": digest(report),
        "isolation": isolation,
        "epoch": int(EPOCH),
        "seeds": seeds,
        "python": version[0],
        "setuptools": version[1],
        "uv": subprocess.run(
            ["uv", "--version"], capture_output=True, text=True, check=True
        ).stdout.split()[1],
        "tested": digest(original),
        "wheels": hashes,
        "entries": len(expected),
        "payload": hashlib.sha256(
            json.dumps(expected, sort_keys=True).encode()
        ).hexdigest(),
        "scope": "Two fresh source and cache directories, same host and pinned build environment. Every member matches the installed and tested archive, including RECORD. Rebuilt wheels compared byte for byte. No cross-host claim.",
    }


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
