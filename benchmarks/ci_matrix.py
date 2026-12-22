"""Run in one project venv at a time under unshare --map-current-user --net."""

import json
import os
import re
import subprocess
import sys
import tempfile
from importlib.metadata import distributions
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require
from disconnected_trial import network
from wheel_probe import probe

from model_pool_mcp.qualification import seal


def suite(name, folder):
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", name, "-v"],
        cwd=HERE.parent,
        check=False,
        text=True,
        capture_output=True,
        timeout=1800,
    )
    log = folder / f"{name}.log"
    log.write_text(result.stderr)
    require(result.returncode == 0, f"Inspect the local {name} log")
    match = re.search(
        r"Ran (\d+) tests in [\d.]+s\s+OK(?: \(skipped=(\d+)\))?\s*$",
        result.stderr,
    )
    require(match and int(match[1]) > 0, "Incomplete summary")
    skipped = sorted(
        line.partition(" ... skipped")[0]
        for line in result.stderr.splitlines()
        if " ... skipped" in line
    )
    require(len(skipped) == int(match[2] or 0), "Unaccounted skip")
    return {
        "ran": int(match[1]),
        "passed": int(match[1]) - len(skipped),
        "skipped": skipped,
        "tests": seal(
            {p.name: digest(p) for p in (HERE.parent / name).glob("test_*.py")}
        ),
    }


def run(wheel, folder):
    initial = network()
    require(not os.getenv("PYTHONPATH"), "Run without PYTHONPATH")
    packages = sorted([d.name, d.version] for d in distributions())
    require(
        all(
            re.fullmatch(r"[a-zA-Z0-9._+-]+", field)
            for pair in packages
            for field in pair
        ),
        "Unexpected distribution",
    )
    expected = json.loads((HERE / "results/stdio-051.json").read_text())
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ):
        for key in list(os.environ):
            if key.startswith("MODEL_POOL_"):
                del os.environ[key]
        os.environ.update(
            MODEL_POOL_HOME=home, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"
        )
        validation = probe(wheel, True)
        require(validation["stdio"] == expected, "MCP compatibility")
        cli = subprocess.run(
            [Path(sys.prefix) / "bin/model-pool", "status"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        require(
            len(json.loads(cli.stdout)["contracts"]) == expected["contracts"],
            "CLI status",
        )
        suites = {k: suite(k, folder) for k in ("tests", "benchmarks")}
    require(initial == network(), "Network changed")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "workflow": digest(HERE.parent / ".github/workflows/ci.yml"),
        "python": sys.version.split()[0],
        "packages": packages,
        "isolation": initial,
        "wheel": validation["wheel"],
        "engine": validation["engine"],
        "wheel_probe": validation["probe"],
        "stdio": digest(HERE / "results/stdio-051.json"),
        "suites": suites,
        "scope": "Local Linux, installed wheel with onnx,code,math. Empty store, isolated network for tests only. No weights. CLI, stdio and package contents checked. Versions observed, not an installation lock.",
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
