"""Repeat all nine methods after an interrupted, unsealed hardware session."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import overlap_trial as trial
from cascade_effect import read
from check import HERE, digest, require
from model_pool_mcp.qualification import seal

ORIGINAL = trial.PLAN
PLAN = HERE / "overlap-restart-plan.json"
WORK = trial.ROOT / "restart"
BASE = trial.freeze
ABORTED = trial.WORK


def freeze():
    pin = BASE()
    old = read(ORIGINAL)
    require(pin == {**old, "hardware": pin["hardware"]}, "Scope change")
    interrupted = {}
    for app in trial.NAMES:
        directory = ABORTED / app
        require(not (directory / "seal").exists(), "Already sealed")
        files = {f.name: digest(f) for f in directory.glob("*.json")}
        interrupted[app] = {"completed_files": len(files), "digest": seal(files)}
    pin["restart"] = {
        "reason": "Execution session lost before sealing any application. Hardware fingerprint changed. Repeat every application from scratch. Exclude all interrupted predictions from scores and costs.",
        "original": digest(ORIGINAL),
        "interrupted": interrupted,
    }
    pin["helpers"][Path(__file__).name] = digest(Path(__file__))
    return pin


def restart():
    return patch.multiple(trial, WORK=WORK, PLAN=PLAN, freeze=freeze)


if __name__ == "__main__":
    with (
        restart(),
        trial.bitext.store(trial.bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        mode = sys.argv[1]
        if mode == "run":
            trial.run(home, sys.argv[2])
        else:
            require(mode in ("plan", "score"), "Action")
            print(
                json.dumps(
                    freeze() if mode == "plan" else trial.score(),
                    indent=2,
                    allow_nan=False,
                )
            )
