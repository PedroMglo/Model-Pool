"""Exercise a clean CPU installation, upgrade and rollback on the local copy."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

ROOT = HERE.parent
PINS = HERE / "local-cpu312.txt"
WHEEL = "model_pool_mcp-0.5.1-py3-none-any.whl"
ORIGINAL = "8adfc21fdf5e2d747c2402cac110b13aace9164dd7109c63df3b0bd751e6bd2b"


def run(bundle):
    verify()
    require(
        sys.version_info[:2] == (3, 12) and sys.platform == "linux",
        "Linux CPython 3.12 required",
    )
    require(shutil.disk_usage(ROOT).free >= 8 * 1024**3, "Storage reserve")
    bundle = bundle.resolve(strict=True)
    require(
        bundle.is_relative_to(ROOT / "artifacts") and bundle.is_dir(), "Project bundle"
    )
    baseline = ROOT / "artifacts/daily-dist" / WHEEL
    require(digest(baseline) == ORIGINAL, "Previous wheel")
    pins = PINS.read_text().splitlines()
    require(
        len(pins) == 130
        and all(
            re.fullmatch(r"[a-z0-9._-]+==[A-Za-z0-9.+-]+ --hash=sha256:[0-9a-f]{64}", p)
            for p in pins
        ),
        "Pins",
    )
    folder = Path(
        tempfile.mkdtemp(dir=ROOT / "artifacts/benchmarks", prefix="offline-full-")
    )
    print(folder, file=sys.stderr, flush=True)
    source = folder / "source"
    source.mkdir()
    for name in ("tests", "examples", "scripts", "src/model_pool_mcp"):
        shutil.copytree(
            ROOT / name, source / name, ignore=shutil.ignore_patterns("__pycache__")
        )
    (source / "docs").mkdir()
    shutil.copyfile(ROOT / "docs/pilot.json", source / "docs/pilot.json")
    shutil.copyfile(ROOT / "pyproject.toml", source / "pyproject.toml")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL_POOL_", "UV_", "PIP_"))
        and k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")
    }
    env.update(
        UV_OFFLINE="1",
        UV_CACHE_DIR=str(folder / "cache"),
        UV_LINK_MODE="clone",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        MODEL_POOL_HOME=str(folder / "empty"),
    )
    (folder / "empty").mkdir()
    (folder / "live").mkdir()
    (folder / "live/models").symlink_to(
        (ROOT / "artifacts/store/models").resolve(strict=True)
    )

    def command(name, *args, live=False):
        settings = env.copy()
        if live:
            settings.update(MODEL_POOL_LIVE="1", MODEL_POOL_HOME=str(folder / "live"))
        with (folder / (name + ".log")).open("x") as err:
            output = subprocess.run(
                args,
                cwd=source,
                env=settings,
                stderr=err,
                stdout=subprocess.PIPE,
                text=True,
                timeout=1800,
                check=True,
            )
        return output.stdout

    py = folder / "env/bin/python"
    command("env", "uv", "venv", "--python", sys.executable, folder / "env")
    install = [
        "uv",
        "pip",
        "install",
        "--python",
        py,
        "--no-index",
        "--find-links",
        bundle,
        "--only-binary=:all:",
    ]
    command("deps", *install, "--require-hashes", "-r", PINS)

    def verify_install(name, wheel, development):
        command(
            name + "-install",
            *install,
            "--reinstall-package",
            "model-pool-mcp",
            str(wheel) + "[full]",
        )
        command(name + "-check", "uv", "pip", "check", "--python", py)
        lines = command(
            name + "-freeze", "uv", "pip", "freeze", "--python", py
        ).splitlines()
        deps = [s for s in lines if not s.startswith("model-pool-mcp ")]
        require(deps == [s.split()[0] for s in pins], "Version drift")
        output = command(
            name,
            py,
            HERE / "wheel_probe.py",
            wheel,
            *(["--development"] if development else []),
        )
        (folder / (name + ".json")).write_text(output)
        return json.loads(output)

    before = verify_install("baseline", baseline, False)
    command(
        "build",
        "uv",
        "build",
        "--wheel",
        "--python",
        py,
        "--no-build-isolation",
        "--out-dir",
        folder / "wheels",
        source,
    )
    try:
        candidate = verify_install("candidate", folder / "wheels" / WHEEL, True)
        command(
            "live", py, "-m", "unittest", "discover", "-s", "tests", "-v", live=True
        )
        log = (folder / "live.log").read_text()
        match = re.search(r"Ran ([0-9]+) tests", log)
        require(match and log.strip().endswith("OK"), "Full test coverage")
    finally:
        after = verify_install("rollback", baseline, False)
        require(before == after, "Rollback")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "pins": digest(PINS),
        "dependencies": len(pins),
        "tests": int(match[1]),
        "baseline": before,
        "candidate": candidate,
        "rollback": after,
        "offline": True,
        "scope": "Linux CPU Python 3.12. Fresh venv and private uv cache. Reassembled pinned dependencies. Pre-existing model files and system tools. No release or remote publication.",
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
