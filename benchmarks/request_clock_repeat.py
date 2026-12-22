"""Repeat the frozen timing cases against the subsequent presentation refactor."""

import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import request_clock as clock
from check import HERE, digest, require
from horizon_trial import save

BUILD = "dispatchclock"
WORK = clock.BASE / BUILD
PLAN = HERE / "dispatch-clock-plan.json"
REPORT = HERE / "results/dispatch-clock.json"
ORIGINAL = clock.REPORT
PRIOR = clock.PLAN


def compare(current, previous):
    require(
        current["table"] == previous["table"]
        and current["engine"] != previous["engine"],
        "Repeat population",
    )
    # The audit's first input is the reference, the second is the candidate.
    clock.audit(dict(zip(clock.BUILDS, (previous, current), strict=True)))


def execute(action):
    with (
        patch.dict(os.environ, clock.SETTINGS),
        patch.multiple(clock, WORK=WORK, PLAN=PLAN, BUILDS=(*clock.BUILDS, BUILD)),
    ):
        original = json.loads(PRIOR.read_bytes())
        pin = clock.plan()
        require(
            {**original, "wheels": {**original["wheels"], BUILD: pin["wheels"][BUILD]}}
            == pin,
            "Changed experiment",
        )
        if action == "plan":
            save(PLAN, pin)
            return
        if action == "run":
            asyncio.run(clock.run(BUILD))
        root = WORK / BUILD
        data = json.loads((root / "responses.json").read_bytes())
        require(
            all(data[k] == v for k, v in clock.installation(BUILD).items())
            and digest(root / "population.csv") == data["table"]
            and dict(Counter((root / "events").read_text().splitlines()))
            == data["events"],
            "Repeat receipts",
        )
    prior = json.loads(ORIGINAL.read_bytes())["requestclock"]
    compare(data, prior)
    result = {
        "adapter": digest(Path(__file__)),
        "reference": digest(ORIGINAL),
        "build": BUILD,
        "result": data,
    }
    if action == "run":
        save(REPORT, result)
    else:
        require(json.loads(REPORT.read_bytes()) == result, "Published repeat")


if __name__ == "__main__":
    require(
        len(sys.argv) == 2 and sys.argv[1] in ("plan", "run", "verify"),
        "plan | run | verify",
    )
    execute(sys.argv[1])
