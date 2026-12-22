"""Recheck the sealed media requests on the rebuilt package, including visible text."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import av_pair as t
import av_score
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save

FIRST = "1871b9372bacbbdab20102c7b3a5d624eee9baa010524105ea0cec24f8de2276"
WORK = t.BASE / "avtext"
WHEEL = t.BASE / "rebuilt-avtext" / t.WHEEL.name
PLAN = HERE / "av-replay-plan.json"
REPORT = HERE / "results/av-replay.json"


def main():
    require(
        digest(t.PLAN) == av_score.BASELINE and digest(av_score.REPORT) == FIRST,
        "Baseline",
    )
    original = read(t.PLAN)
    reference = read(av_score.REPORT)
    sha = read(HERE / "results/offline-avtext.json")["installation"]["candidate"][
        "wheel"
    ]
    require(
        digest(t.WHEEL) == original["wheel"]
        and digest(WHEEL) == sha
        and reference["scorer"] == digest(Path(av_score.__file__)),
        "Packages and scorer",
    )
    with ZipFile(t.WHEEL) as old, ZipFile(WHEEL) as new:
        files = {k for k in old.namelist() if k.startswith("model_pool_mcp/")}
        require(
            files == {k for k in new.namelist() if k.startswith("model_pool_mcp/")}
            and {k for k in files if old.read(k) != new.read(k)}
            == {"model_pool_mcp/decisions.py", "model_pool_mcp/presentation.py"},
            "Engine delta",
        )
    base = t.pin

    def pin():
        spec = base()
        require(
            spec == {**original, "wheel": sha, "engine": spec["engine"]}
            and spec["engine"] != original["engine"],
            "Changed conditions",
        )
        return {
            **spec,
            "baseline": FIRST,
            "first_plan": av_score.BASELINE,
            "replay": digest(Path(__file__)),
            "scorer": reference["scorer"],
        }

    with (
        patch.object(t, "WORK", WORK),
        patch.object(t, "WHEEL", WHEEL),
        patch.object(t, "SHA", sha),
        patch.object(t, "PLAN", PLAN),
        patch.object(t, "pin", pin),
    ):
        if sys.argv[1:] == ["pin"]:
            save(PLAN, pin())
        elif sys.argv[1:] == ["run"]:
            asyncio.run(t.run(pin()))
        else:
            require(sys.argv[1:] == ["score"], "Action")
            av_score.score(WORK, PLAN, REPORT)


if __name__ == "__main__":
    main()
