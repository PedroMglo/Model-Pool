"""Check the expanded suite and replay unchanged pairlimit validation on its original files."""

import runpy
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import reuse_check
from check import HERE, digest, require
from delivery import read
from textscan_check import NETWORK, RESULTS

ADDITION = HERE / "test_direction.py"
EXTENDED = RESULTS / "readme-direction.json"
ORIGINAL = RESULTS / "source-pairlimit.json"
TOOLS = ("pairlimit_check", "textscan_delivery", "clean_rehearsal")


def verify_extension():
    require(
        digest(EXTENDED)
        == "bece0ff8a6a1087a2442d2d1e6ba73a0f9463322af50362ff130ac88110d1687",
        "Changed extension receipt",
    )
    current = read(EXTENDED)
    old = read(ORIGINAL)
    files = current["files"]
    require(
        "benchmarks/test_direction.py" in files
        and all(
            digest(HERE.parent / name) == checksum for name, checksum in files.items()
        ),
        "Changed extension files",
    )
    require(
        current["wheel"] == old["wheel"]
        and current["daily"] == read(RESULTS / "daily-direction.json"),
        "Changed package or daily receipt",
    )
    profiles = current["benchmark_profiles"]
    require(
        [r["python"] for r in profiles] == ["3.11.15", "3.12.13", "3.13.14"],
        "Profile coverage",
    )
    complete = reuse_check.suite_hash("benchmarks")
    for row in profiles:
        require(
            row["network"] == NETWORK
            and row["wheel"] == old["wheel"]
            and row["suite"]
            == {"ran": 979, "passed": 979, "skipped": [], "tests": complete},
            "Expanded suite",
        )
    return old


def main(name, args):
    require(
        name in TOOLS, "Expected pairlimit_check, textscan_delivery or clean_rehearsal"
    )
    if name != "pairlimit_check":
        require(args[:2] == ["--revision", "pairlimit"], "Only pairlimit")
    old = verify_extension()
    # Only the historical suite inventory is read through this view. The
    # package, receipt, validators and current engine tests stay in place.
    with tempfile.TemporaryDirectory(
        dir=HERE.parent / "artifacts/benchmarks"
    ) as folder:
        root = Path(folder)
        (root / "tests").symlink_to(HERE.parent / "tests", target_is_directory=True)
        inventory = root / "benchmarks"
        inventory.mkdir()
        for test in HERE.glob("test_*.py"):
            if test != ADDITION:
                (inventory / test.name).symlink_to(test)
        script = HERE / (name + ".py")
        with (
            patch.object(reuse_check, "ROOT", root),
            patch.object(sys, "argv", [str(script), *args]),
        ):
            require(
                reuse_check.suite_hash("benchmarks") == old["benchmarks"]
                and reuse_check.suite_hash("tests") == old["tests"],
                "Historical suites",
            )
            runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
