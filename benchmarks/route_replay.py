"""Re-run the frozen route diagnostic with an advisory preview."""

import asyncio
import json
import sys
from unittest.mock import patch

import route_matrix as trial
from check import HERE, digest, require
from horizon_trial import save

PLAN = HERE / "route-replay-plan.json"
ORIGINAL = trial.plan
BASELINE = trial.PLAN


def plan():
    current = ORIGINAL()
    before = json.loads(BASELINE.read_text())
    engine = current["engine"]
    require(
        engine != before["engine"] and current == {**before, "engine": engine},
        "Only the engine may change",
    )
    return {
        **current,
        "adapter": digest(HERE / "route_replay.py"),
        "baseline_plan": digest(BASELINE),
        "baseline": digest(HERE / "results/route-matrix.json"),
        "expectation": "Unchanged responses. Predict active encoders, exclusions and lack of evidence on each admitted preview. No consensus possible on this fixture.",
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        with patch.multiple(trial, PLAN=PLAN, plan=plan):
            output = asyncio.run(trial.run())
        print(json.dumps(output, sort_keys=True, allow_nan=False, indent=2))
