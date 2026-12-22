"""Cross-check a clean installation against the four grantwatch regression profiles."""

import argparse
import tempfile
from pathlib import Path
from unittest.mock import patch

import delivery
import reuse_check
from check import HERE, LOCK, digest, require
from clean_rehearsal import PINS_SHA, RESULTS, save
from delivery import read
from offline_trial import ORIGINAL, WHEEL

INSTALL = RESULTS / "offline-grantwatch.json"
REBUILD = RESULTS / "rebuilt-grantwatch.json"
RECEIPT = RESULTS / "delivery-grantwatch.json"
MATRIX = RESULTS / "reuse-grantwatch.json"
SOURCE = RESULTS / "source-grantwatch.json"
STORES = RESULTS / "stores-grantwatch.json"


def compare_reports(report, rebuilt, matrix):
    clean = report["installation"]
    profile = matrix["profiles"]["full"]
    expected = {
        k: v for k, v in profile.items() if k not in ("suites", "python", "engine")
    }
    # The installation probe uses an empty store. Regression discovery uses live weights.
    candidate = clean["candidate"]
    stores = read(STORES)
    require(
        stores["matrix"] == digest(MATRIX)
        and stores["thread_limit"] == 1
        and stores["wheel"] == candidate["wheel"]
        and stores["empty"] == candidate["engine"]
        and stores["live"] == profile["engine"]
        and stores["empty"] != stores["live"],
        "Different store fingerprints",
    )
    require(
        report["different_namespace"] is True
        and report["isolation"] == "unshare --map-current-user --net"
        and report["before_and_after"] == rebuilt["isolation"] == matrix["isolation"]
        and report["adapter"] == digest(HERE / "disconnected_trial.py")
        and report["probe"] == digest(HERE / "wheel_probe.py")
        and clean["adapter"] == digest(HERE / "offline_trial.py")
        and clean["pins"] == PINS_SHA
        and clean["dependencies"]
        == report["rehearsal"]["verified_wheels_before_and_after"]
        == 130
        and report["rehearsal"]["adapter"] == digest(HERE / "clean_rehearsal.py")
        and report["rehearsal"]["regression"] == digest(SOURCE),
        "Clean trial provenance",
    )
    require(
        clean["baseline"]
        == clean["rollback"]
        == read(RESULTS / "offline-naturalview.json")["installation"]["baseline"]
        and clean["baseline"]["wheel"] == ORIGINAL
        and {k: v for k, v in candidate.items() if k != "engine"} == expected
        and clean["tests"] == profile["suites"]["tests"]["passed"] > 0
        and candidate["wheel"] == rebuilt["tested"] == matrix["wheel"]
        and rebuilt["protocol"] == clean["protocol"] == LOCK
        and rebuilt["adapter"] == digest(HERE / "rebuild_wheel.py")
        and rebuilt["wheels"] == [matrix["wheel"]] * 2
        and rebuilt["seeds"] == [1, 877]
        and rebuilt["python"] == profile["python"],
        "Different baseline, candidate, test coverage or rebuild",
    )


def check(folder=None, wheel=None):
    matrix = read(MATRIX)
    require(reuse_check.check(wheel) == read(SOURCE), "Development regression")
    compare_reports(read(INSTALL), read(REBUILD), matrix)
    extra = {
        "validator": digest(Path(__file__)),
        "regression": digest(SOURCE),
        "matrix": digest(MATRIX),
        "stores": digest(STORES),
        "baseline_receipt": digest(RESULTS / "offline-naturalview.json"),
    }
    # Materialise the reduced profiles only for the historical delivery validator.
    with tempfile.TemporaryDirectory(dir=HERE.parent / "artifacts/benchmarks") as tmp:
        profiles = []
        for name in ("ci311", "ci312", "ci313"):
            path = Path(tmp) / (name + "-grantwatch.json")
            save(path, matrix["profiles"][name])
            profiles.append(path)
        with patch.multiple(delivery, INSTALL=INSTALL, REBUILD=REBUILD, CI=profiles):
            if folder is not None:
                require(
                    digest(folder / "offline.json") == digest(INSTALL)
                    and digest(folder / "rebuilt.json") == digest(REBUILD)
                    and digest(folder / "store-probes.json") == digest(STORES),
                    "Different trial",
                )
                pin = delivery.create(folder)
                delivery.confirm_wheel(folder / "rebuilt" / WHEEL, pin)
                pin["cross_checks"] = extra
            else:
                pin = read(RECEIPT)
                require(pin["cross_checks"] == extra, "Changed validation inputs")
                delivery.validate(pin)
            if wheel:
                delivery.confirm_wheel(wheel, pin)
            return pin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installation", type=Path)
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    receipt = check(args.installation, args.wheel)
    if args.installation:
        save(RECEIPT, receipt)
    print("Verified", receipt["archive"])
