"""Re-evaluate schema key inspection with identical documents and prompts."""

from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import schema_pair as t
from av_refs import read
from check import HERE, digest, require

FIRST_PIN = "a412c8b7b90fc3644d92bf860029ce4a88571ae74a09c2e82f8eedacd089b5dc"
FIRST = "0f66cdc7593eeb2fa724997d6e356dfaa8d1ff04b2fa7fc4ddbc31f7031f9c85"
WORK = t.BASE / "jsonkeys"
WHEEL = t.BASE / "rebuilt-jsonkeys" / t.WHEEL.name
PLAN = HERE / "schema-replay-plan.json"
REPORT = HERE / "results/schema-replay.json"


def main():
    require(digest(t.PLAN) == FIRST_PIN and digest(t.REPORT) == FIRST, "Reference")
    original = read(t.PLAN)
    sha = read(HERE / "results/offline-jsonkeys.json")["installation"]["candidate"][
        "wheel"
    ]
    require(digest(t.WHEEL) == original["wheel"] and digest(WHEEL) == sha, "Wheel")
    with ZipFile(t.WHEEL) as old, ZipFile(WHEEL) as new:
        files = {k for k in old.namelist() if k.startswith("model_pool_mcp/")}
        require(
            files == {k for k in new.namelist() if k.startswith("model_pool_mcp/")}
            and {k for k in files if old.read(k) != new.read(k)}
            == {"model_pool_mcp/extended.py", "model_pool_mcp/presentation.py"},
            "Engine delta",
        )
    base = t.pin

    def pin():
        spec = base()
        require(
            spec == {**original, "wheel": sha, "engine": spec["engine"]}
            and spec["engine"] != original["engine"],
            "Conditions",
        )
        return {
            **spec,
            "baseline": FIRST,
            "first_plan": FIRST_PIN,
            "replay": digest(Path(__file__)),
        }

    with patch.multiple(
        t, WORK=WORK, WHEEL=WHEEL, SHA=sha, PLAN=PLAN, REPORT=REPORT, pin=pin
    ):
        t.main()


if __name__ == "__main__":
    main()
