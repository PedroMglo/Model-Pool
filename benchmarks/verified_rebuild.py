"""Reproduce the exact tested development wheel under a fixed build-only umask."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from check import HERE, LOCK, digest, require
from disconnected_trial import network
from rebuild_wheel import ROOT, WHEEL

BUILDER = HERE / "rebuild_wheel.py"


def confirm(receipt, expected, staged):
    require(
        receipt["protocol"] == LOCK
        and receipt["adapter"] == digest(BUILDER)
        and len(set(receipt["seeds"])) == 2
        and receipt["tested"] == expected == digest(staged)
        and receipt["wheels"] == [expected, expected],
        "The rebuilt archive differs from the tested wheel",
    )


def rebuild(folder, report, output):
    # Keep the original rebuild adapter and all historical receipts verifiable.
    network()
    base = (ROOT / "artifacts/benchmarks").resolve(strict=True)
    target = output.resolve()
    require(
        target.is_relative_to(base) and not target.exists(),
        "New project output required",
    )
    info = json.loads(report.read_bytes())["installation"]
    expected = info["candidate"]["wheel"]
    require(
        info["tests"] > 0 and info["baseline"] == info["rollback"] and info["offline"],
        "Unverified installation",
    )
    with tempfile.TemporaryDirectory(dir=base) as temp:
        private = Path(temp) / "build"
        proc = subprocess.run(
            [sys.executable, BUILDER, folder, report, private],
            umask=0o022,
            check=True,
            stdout=subprocess.PIPE,
            timeout=300,
        )
        receipt = json.loads(proc.stdout)
        staged = private / WHEEL
        confirm(receipt, expected, staged)
        target.mkdir(mode=0o700)
        with staged.open("rb") as src, (target / WHEEL).open("xb") as dst:
            shutil.copyfileobj(src, dst)
        require(digest(target / WHEEL) == expected, "Copy mismatch")
    return {"guard": digest(Path(__file__)), "build_umask": "022", "rebuild": receipt}


if __name__ == "__main__":
    print(json.dumps(rebuild(*map(Path, sys.argv[1:])), indent=2))
