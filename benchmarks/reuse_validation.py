"""Offline regression against existing project dependencies, without cloning caches.

Run under unshare --map-current-user --net. This is not a clean-install trial.
"""

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from rebuild_wheel import build

BASE = HERE.parent / "artifacts/benchmarks/v1"


def prepare(base, folder, wheel):
    # Share top-level dependencies only. Neither the old distribution metadata
    # nor old package modules should be discoverable by the new interpreter.
    source = next((base / "lib").glob("python*/site-packages"))
    env = folder / "env"
    subprocess.run(
        [base / "bin/python", "-m", "venv", "--without-pip", env],
        check=True,
        timeout=60,
    )
    python = env / "bin/python"
    subprocess.run(
        ["uv", "pip", "install", "--no-index", "--no-deps", "--python", python, wheel],
        check=True,
        timeout=60,
        capture_output=True,
    )
    target = env / "lib" / source.parent.name / "site-packages"
    for item in source.iterdir():
        name = item.name
        if name in {"__pycache__", "model_pool_mcp"} or name.startswith(
            "model_pool_mcp-"
        ):
            continue
        require(item.resolve().is_relative_to(base), "External package")
        (target / name).symlink_to(item)
    return python


def run(base, out):
    verify()
    isolation = network()
    root = BASE.resolve(strict=True)
    require(
        base.is_dir() and base.parent == root and out.parent == root and out != base,
        "Project paths",
    )
    out.mkdir(mode=0o700)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL_POOL_", "UV_", "PYTHON", "PIP_"))
        and k != "VIRTUAL_ENV"
    }
    env.update(
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        UV_CACHE_DIR=str(out / "cache"),
        PYTHONDONTWRITEBYTECODE="1",
        TMPDIR=str(out),
        XDG_CACHE_HOME=str(out / "xdg"),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        OMP_NUM_THREADS="1",
        OMP_THREAD_LIMIT="1",
        OPENBLAS_NUM_THREADS="1",
    )
    with (
        patch.dict(os.environ, env, clear=True),
        (root / (base.name + ".lock")).open("a") as lease,
    ):
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        copies = [build(base / "full/bin/python", out / str(n), n) for n in (1, 877)]
        wheel = copies[0]
        require(digest(wheel) == digest(copies[1]), "Rebuild mismatch")
        reports = {}
        for profile in ("full", "ci311", "ci312", "ci313"):
            folder = out / profile
            folder.mkdir()
            source = base / profile
            if profile != "full":
                source /= "env"
            python = prepare(source, folder, wheel)
            home = folder / "home"
            home.mkdir()
            settings = dict(env, MODEL_POOL_HOME=str(home))
            if profile == "full":
                (home / "models").symlink_to(
                    (HERE.parent / "artifacts/store/models").resolve(strict=True)
                )
                settings["MODEL_POOL_LIVE"] = "1"
            print(profile, file=sys.stderr, flush=True)
            with (folder / "report.json").open("x") as output:
                subprocess.run(
                    [python, Path(__file__).resolve(), "--suite", wheel, folder],
                    env=settings,
                    stdout=output,
                    check=True,
                    timeout=3600,
                )
            report = json.loads((folder / "report.json").read_bytes())
            require(report["wheel"] == digest(wheel), "Wheel drift")
            reports[profile] = report
        require(network() == isolation, "Network changed")
        full = reports["full"]["suites"]["tests"]
        for profile, row in reports.items():
            tests = row["suites"]["tests"]
            require(
                tests["tests"] == full["tests"]
                and tests["ran"] == full["ran"]
                and len(tests["skipped"]) == (0 if profile == "full" else 7),
                "Test matrix",
            )
        return {
            "protocol": LOCK,
            "adapter": digest(Path(__file__)),
            "basis": base.name,
            "wheel": digest(wheel),
            "seeds": [1, 877],
            "isolation": isolation,
            "profiles": reports,
            "scope": "Offline regression only. Fresh package, shared project dependencies. No clean installation or rollback qualification.",
        }


def suite(wheel, folder):
    from ci_matrix import run as matrix
    from ci_matrix import suite as tests
    from wheel_probe import probe

    network()
    if folder.name != "full":
        report = matrix(wheel, folder)
        require(report["python"].split(".")[:2] == ["3", folder.name[3:]], "Python")
        report.pop("scope")
        return report
    result = probe(wheel, True)
    result["suites"] = {"tests": tests("tests", folder)}
    result["python"] = sys.version.split()[0]
    return result


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--suite":
        report = suite(*map(Path, sys.argv[2:]))
    elif len(sys.argv) == 3:
        report = run(*(Path(p).resolve() for p in sys.argv[1:]))
    else:
        raise SystemExit(
            "Expected an existing project basis and a new output directory"
        )
    print(json.dumps(report, indent=2))
