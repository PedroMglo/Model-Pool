"""Repeat only the committed meter diagnostic with a revised language router."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import meter_score
import meter_trial as trial
from check import HERE, digest, require
from horizon_trial import save

BASE = "57174951818deb3789925f99e415a401353cc7c44afb4ebfb65184139d8c6344"
FIRST = "69ca8754bc2516aff30c8f399d5db6de13da5f2b37969ce1b5f39177a512e409"
ROOT = trial.ROOT.parent / "meterfix"
WHEEL = ROOT.parent / "rebuilt-meterfix" / trial.WHEEL.name
PLAN = HERE / "meter-replay-plan.json"
REPORT = HERE / "results/meter-replay.json"


def plan(base, pin):
    expected = {**base, "engine": pin["engine"], "worker_wheel": pin["worker_wheel"]}
    require(expected == pin and base["engine"] != pin["engine"], "More than a rebuild")
    return {
        **pin,
        "files": {**pin["files"], "meter_replay.py": digest(Path(__file__))},
        "original_plan": BASE,
        "first_report": FIRST,
    }


def main(action):
    require(
        digest(trial.PLAN) == BASE and digest(trial.REPORT) == FIRST,
        "Original campaign",
    )
    base = json.loads(trial.PLAN.read_text())
    sha = json.loads((HERE / "results/offline-meterfix.json").read_text())[
        "installation"
    ]["candidate"]["wheel"]
    require(
        digest(trial.WHEEL) == base["worker_wheel"] and digest(WHEEL) == sha, "Wheel"
    )
    with ZipFile(trial.WHEEL) as old, ZipFile(WHEEL) as new:
        files = {k for k in old.namelist() if k.startswith("model_pool_mcp/")}
        require(
            files == {k for k in new.namelist() if k.startswith("model_pool_mcp/")}
            and {k for k in files if old.read(k) != new.read(k)}
            == {"model_pool_mcp/decisions.py"},
            "Unexpected change",
        )
    original = trial.pin
    with (
        patch.object(trial, "ROOT", ROOT),
        patch.object(trial, "WHEEL", WHEEL),
        patch.object(trial, "SHA", sha),
        patch.object(trial, "PLAN", PLAN),
        patch.object(trial, "REPORT", REPORT),
        patch.object(trial, "pin", lambda grid: plan(base, original(grid))),
    ):
        if action == "score":
            return meter_score.main()
        grid = trial.energy.load()
        pin = trial.pin(grid)
        if action == "pin":
            save(PLAN, pin)
        else:
            require(action == "run", "Action")
            asyncio.run(trial.run(grid, pin))


if __name__ == "__main__":
    main(sys.argv[1])
