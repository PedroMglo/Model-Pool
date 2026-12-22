"""Keep the archived baseline sentinel distinct from the current pack in the harness."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

import interface_trial as original
from check import HERE, digest, require

trial = original.trial
PLAN = HERE / "interface-resume-plan.json"
FOLDER = original.WORK / "retry"
VERSION = original.VERSION
FIRST = "93142946dad4b8ade09a0fde67f9bf27b0316139b5f1b39f01c9fe837182329d"


def resume():
    with patch.object(trial, "VERSIONS", (VERSION,)):
        spec = original.pin()
    require(
        digest(original.PLAN) == FIRST
        and spec == json.loads(original.PLAN.read_bytes()),
        "Original study",
    )
    return {
        **spec,
        "original": FIRST,
        "harness": digest(Path(__file__)),
        "initial": {
            k: digest(original.WORK / k)
            for k in ("run.log", "naturalview/events", "naturalview/logs")
        },
        "correction": "The single version was also the first index, so the historical solve-only branch stopped all three routes before selection on case zero. No completed pack. Four workers including one CLI. Preserve those logs and run the entire fixed study with a distinct unused baseline slot. Report first budget as replay separately.",
    }


def main(action):
    with patch.multiple(
        trial,
        WORK=FOLDER,
        PLAN=PLAN,
        pin=resume,
        inventory=original.inventory,
        alternatives=original.alternatives,
        BUDGETS=original.BUDGETS,
        VERSIONS=("historical", VERSION),
        wheel=lambda key: (
            original.WORK.parent
            / ("rebuilt-" + key)
            / "model_pool_mcp-0.5.1-py3-none-any.whl"
        ),
    ):
        if action == "pin":
            data = resume()
            target = PLAN
        else:
            require(action == "run", "Action")
            data = asyncio.run(trial.run(VERSION))
            target = HERE / "results/interface-pack.json"
        with target.open("x") as f:
            print(json.dumps(data, sort_keys=True, indent=2, allow_nan=False), file=f)
        print(digest(target))


if __name__ == "__main__":
    main(sys.argv[1])
