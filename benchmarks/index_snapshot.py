"""Reproduce the two index reports against the exact earlier package source."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import index_trial
import question_history
from check import HERE, LOCK, digest, require
from disconnected_trial import network

from model_pool_mcp import retrieval

RESULTS = HERE / "results"


def validate(source):
    delivery = json.loads((RESULTS / "delivery-supportlimit.json").read_text())
    plan = json.loads(index_trial.PLAN.read_text())
    module = "model_pool_mcp/retrieval.py"
    require(
        delivery["protocol"] == plan["protocol"] == LOCK
        and delivery["contents"][module] == plan["files"][f"src/{module}"]
        and all(
            digest(source / name) == expected
            for name, expected in delivery["contents"].items()
            if name.startswith("model_pool_mcp/")
        ),
        "Run with the original supportlimit package on PYTHONPATH",
    )


def replay(name):
    network()
    source = Path(retrieval.__file__).resolve().parents[1]
    validate(source)
    with tempfile.TemporaryDirectory() as temp:
        # The frozen adapter records relative source paths. Reconstruct only its
        # three lookup roots, preserving the original plan and every digest check.
        root = Path(temp)
        for folder, path in (
            ("src", source),
            ("benchmarks", HERE),
            ("examples", HERE.parent / "examples"),
        ):
            (root / folder).symlink_to(path, target_is_directory=True)
        with patch.object(index_trial, "HERE", root / "benchmarks"):
            if name == "index":
                pin = index_trial.plan()
                require(pin == json.loads(index_trial.PLAN.read_text()), "Plan drift")
                return index_trial.report(pin)
            require(name == "history", "Choose index or history")
            return question_history.audit()


if __name__ == "__main__":
    print(json.dumps(replay(sys.argv[1]), indent=2, sort_keys=True, allow_nan=False))
