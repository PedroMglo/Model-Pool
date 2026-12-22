"""Repeat the fixed forms after changing only the native field selector."""

import json
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import header_pair as t
from check import HERE, digest, require

FIRST_PIN = "bba6417d4980e8f2060435596c70dba9e3f3aaf3bd7868faa5a1a81b1999b0ea"
FIRST = "3822fe79be91131620314133566b2e092ad891621223d48fc34af93dabf9fb4f"
ROOT = t.BASE / "headerfix"
WHEEL = t.BASE / "rebuilt-headerfix" / t.WHEEL.name
PLAN = HERE / "header-replay-plan.json"
REPORT = HERE / "results/header-replay.json"


def main():
    require(digest(t.PLAN) == FIRST_PIN and digest(t.REPORT) == FIRST, "Reference")
    original = json.loads(t.PLAN.read_text())
    sha = json.loads((HERE / "results/offline-headerfix.json").read_text())[
        "installation"
    ]["candidate"]["wheel"]
    require(
        digest(t.WHEEL) == original["worker_wheel"] and digest(WHEEL) == sha, "Wheel"
    )
    with ZipFile(t.WHEEL) as old, ZipFile(WHEEL) as new:
        files = {k for k in old.namelist() if k.startswith("model_pool_mcp/")}
        require(
            files == {k for k in new.namelist() if k.startswith("model_pool_mcp/")}
            and {k for k in files if old.read(k) != new.read(k)}
            == {"model_pool_mcp/native.py"},
            "Unexpected change",
        )
    base = t.pin
    prior = t.ROOT

    def pin(rows):
        spec = base(rows)
        require(
            spec == {**original, "engine": spec["engine"], "worker_wheel": sha}
            and spec["engine"] != original["engine"],
            "Reference conditions",
        )
        return {
            **spec,
            "baseline": FIRST,
            "first_plan": FIRST_PIN,
            "replay": digest(Path(__file__)),
        }

    with (
        patch.object(t, "ROOT", ROOT),
        patch.object(t, "WHEEL", WHEEL),
        patch.object(t, "SHA", sha),
        patch.object(t, "PLAN", PLAN),
        patch.object(t, "REPORT", REPORT),
        patch.object(t, "pin", pin),
    ):
        if sys.argv[1:] == ["score"]:
            a, b = [
                json.loads((root / "results.json").read_text())
                for root in (prior, ROOT)
            ]
            require(
                all(
                    r["key"] == s["key"] and r["input"] == s["input"]
                    for r, s in zip(a, b, strict=True)
                ),
                "Input mismatch",
            )
        t.main()


if __name__ == "__main__":
    main()
