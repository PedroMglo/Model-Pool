"""Check that extracting the answer formatter preserves the full transport result."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

import minds_replay as first
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

PLAN = HERE / "minds-repeat-plan.json"
ORIGINAL = HERE / "results/minds-replay.json"
base_plan = first.plan


def plan():
    return {
        **base_plan(),
        "installation": digest(HERE / "results/offline-rankreply.json"),
        "repeat_adapter": digest(Path(__file__)),
        "original": digest(ORIGINAL),
    }


async def run():
    with patch.multiple(first, PLAN=PLAN, plan=plan):
        data = await first.run()
    original = read(ORIGINAL)
    require(
        all(
            data[k] == original[k]
            for k in ("sealed", "cases", "controls", "models", "generations", "version")
        ),
        "Transport drift",
    )
    return data


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        print(json.dumps(asyncio.run(run()), sort_keys=True, allow_nan=False, indent=2))
