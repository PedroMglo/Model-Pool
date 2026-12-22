"""Exercise an installed release candidate against the historical stdio contract."""

import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require
from ci_matrix import suite
from disconnected_trial import network
from wheel_probe import probe

from model_pool_mcp import __version__


def run(wheel, folder):
    before = network()
    require(not os.getenv("PYTHONPATH"), "Installed package required")
    require(
        version("model-pool-mcp") == __version__
        and wheel.name.startswith(f"model_pool_mcp-{__version__}-"),
        "Package version",
    )
    reference = HERE / "results/stdio-051.json"
    expected = json.loads(reference.read_text())
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ):
        for key in list(os.environ):
            if key.startswith("MODEL_POOL_"):
                del os.environ[key]
        os.environ.update(
            MODEL_POOL_HOME=home, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"
        )
        validation = probe(wheel, True)
        require(
            validation["stdio"] == {**expected, "engine": __version__},
            "MCP compatibility",
        )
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
    require(before == network(), "Network drift")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "runner": digest(HERE / "ci_matrix.py"),
        "python": sys.version.split()[0],
        "reference": digest(reference),
        "isolation": before,
        "installation": validation,
        "suites": suites,
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
