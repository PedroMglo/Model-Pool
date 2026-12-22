"""Recheck the original rateproof delivery after later benchmark-only additions."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from check import HERE, digest, require
from delivery import read
from reuse_check import suite_hash


def check(wheel=None):
    original = read(HERE / "results/source-rateproof.json")
    require(original["tests"] == suite_hash("tests"), "Engine tests changed")
    with tempfile.TemporaryDirectory(dir=HERE.parent / "artifacts/benchmarks") as tmp:
        root = Path(tmp)
        (root / "artifacts/benchmarks").mkdir(parents=True)
        for name in ("src", "tests", "pyproject.toml"):
            (root / name).symlink_to(HERE.parent / name)
        folder = root / "benchmarks"
        folder.mkdir()
        for p in HERE.iterdir():
            if p.name == "test_registry_rate.py":
                continue
            if p.name == "test_promotion_review.py":
                shutil.copyfile(
                    HERE / "archive/test_promotion_review_rateproof.py.txt",
                    folder / p.name,
                )
            elif p.suffix == ".py":
                shutil.copyfile(p, folder / p.name)
            elif p.name in (
                "results",
                "v1",
                "local-cpu312.txt",
                "rate-proof-plan.json",
            ):
                (folder / p.name).symlink_to(p)
        args = ["--wheel", str(wheel.resolve())] if wheel else []

        def run(script, *extra):
            return subprocess.check_output(
                [sys.executable, "-EBs", str(folder / script), *extra], cwd=root
            )

        for script, opts in (
            ("rateproof_check.py", args),
            ("textscan_delivery.py", ["--revision", "rateproof", *args]),
        ):
            require(
                run(script, *opts).decode().strip() == "Verified " + original["wheel"],
                "Original receipt",
            )
        controls = HERE / "results/controls-rateproof.json"
        require(
            run("textscan_delivery.py", "--revision", "rateproof", "--controls")
            == controls.read_bytes(),
            "Negative controls",
        )
        return original["wheel"], digest(controls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    print(
        "Verified original rateproof package and controls",
        *check(parser.parse_args().wheel),
    )
