"""Run the pinned Linux installation probe with a disposable private work area."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import disconnected_trial
import offline_trial
import rebuild_wheel
import reuse_check
from check import HERE, digest, require
from offline_trial import PINS, ROOT

BASE = ROOT / "artifacts/benchmarks"
RESULTS = HERE / "results"
PINS_SHA = "0903b3fc9387c78134dc00ca8b10f12c75c272369cb38b467ee2f5e6c0651975"


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, indent=2), file=f)


def inventory(bundle):
    require(digest(PINS) == PINS_SHA, "Dependency lock drift")
    hashes = sorted(line.split("sha256:")[1] for line in PINS.read_text().splitlines())
    actual = []
    for path in bundle.iterdir():
        require(
            path.is_file() and not path.is_symlink() and path.suffix == ".whl",
            "Bundle entry",
        )
        with path.open("rb") as f:
            actual.append(hashlib.file_digest(f, "sha256").hexdigest())
    require(
        len(hashes) == 130 and sorted(actual) == hashes, "Unexpected wheel inventory"
    )
    return len(actual)


def rehearse(bundle, output, wheel, parent, revision="grantwatch"):
    require(
        revision
        in (
            "grantwatch",
            "textscan",
            "roworder",
            "claimpath",
            "pairnli",
            "pairlimit",
            "linproof",
            "workeruid",
            "rateproof",
            "traceaudit",
        ),
        "Unknown revision",
    )
    validator = reuse_check
    if revision == "textscan":
        import textscan_check as validator
    elif revision == "roworder":
        import roworder_check as validator
    elif revision == "claimpath":
        import claimpath_check as validator
    elif revision == "pairnli":
        import pairnli_check as validator
    elif revision == "pairlimit":
        import pairlimit_check as validator
    elif revision == "linproof":
        import linproof_check as validator
    elif revision == "workeruid":
        import workeruid_check as validator
    elif revision == "rateproof":
        import rateproof_check as validator
    elif revision == "traceaudit":
        import traceaudit_check as validator
    receipt = RESULTS / f"source-{revision}.json"
    source = json.loads(receipt.read_text())
    require(validator.check(wheel) == source, "Regression receipt")
    require(Path("/proc/self/ns/net").stat().st_ino != parent, "Shared namespace")
    disconnected_trial.network()
    count = inventory(bundle)
    with tempfile.TemporaryDirectory(dir=BASE, prefix="trial-") as tmp:
        work = Path(tmp)
        os.environ.update(TMPDIR=tmp, HOME=tmp, XDG_CACHE_HOME=str(work / "xdg"))
        tempfile.tempdir = tmp
        folder = work / "run"

        # Redirect only the allocation made by the historical offline probe.
        def allocate(*, dir, prefix):
            require(dir == BASE and prefix == "offline-full-", "Unknown workspace")
            folder.mkdir()
            return str(folder)

        def bounded(args, *, check, **kwargs):
            if HERE / "wheel_probe.py" in args:
                args = ["timeout", "--kill-after=5", "30", *args]
            result = subprocess.run(args, check=check, **kwargs)
            if revision != "grantwatch" and list(args[1:4]) == [
                "-m",
                "unittest",
                "discover",
            ]:
                # Sample the fresh candidate between its live tests and rollback.
                subprocess.run(
                    [
                        args[0],
                        "-IB",
                        HERE / "grantwatch_stores.py",
                        folder,
                        "--revision",
                        revision,
                    ],
                    env={
                        "PATH": os.environ["PATH"],
                        "HOME": tmp,
                        "TMPDIR": tmp,
                        "LANG": "C.UTF-8",
                        "HF_HUB_OFFLINE": "1",
                        "OMP_THREAD_LIMIT": "1",
                    },
                    check=True,
                    timeout=30,
                )
            return result

        try:
            with patch.multiple(
                offline_trial,
                tempfile=SimpleNamespace(mkdtemp=allocate),
                subprocess=SimpleNamespace(PIPE=subprocess.PIPE, run=bounded),
            ):
                report = disconnected_trial.check(bundle, parent)
            full = report["installation"]
            expected = json.loads((RESULTS / f"reuse-{revision}.json").read_text())
            if revision != "grantwatch":
                require((folder / "store-probes.json").is_file(), "Missing store audit")
            require(
                full["candidate"]["wheel"] == source["wheel"]
                and full["tests"]
                == expected["profiles"]["full"]["suites"]["tests"]["passed"]
                and full["dependencies"] == count == inventory(bundle),
                "Clean installation differs from regression",
            )
            report["rehearsal"] = {
                "adapter": digest(Path(__file__)),
                "verified_wheels_before_and_after": count,
                "regression": digest(receipt),
                "retained": "Logs, probes, source snapshot and wheels only. Temporary environment and private caches scoped to this run.",
            }
            install = output / "offline.json"
            save(install, report)
            rebuilt = rebuild_wheel.run(folder, install, output / "rebuilt")
            require(rebuilt["wheels"] == [source["wheel"]] * 2, "Rebuild differs")
            save(output / "rebuilt.json", rebuilt)
            shutil.copytree(folder / "wheels", output / "wheels")
            for name in ("tests", "src/model_pool_mcp"):
                shutil.copytree(
                    folder / "source" / name,
                    output / "source" / name,
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
            shutil.copyfile(
                folder / "source/pyproject.toml", output / "source/pyproject.toml"
            )
        finally:
            for path in folder.glob("*"):
                if (
                    path.suffix in {".log", ".json"}
                    and path.is_file()
                    and not path.is_symlink()
                ):
                    shutil.copyfile(path, output / path.name)
    require(not work.exists(), "Transient directory retained")
    print(full["tests"], "tests, rollback and two identical rebuilds", source["wheel"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--parent", type=int, required=True)
    parser.add_argument(
        "--revision",
        choices=(
            "grantwatch",
            "textscan",
            "roworder",
            "claimpath",
            "pairnli",
            "pairlimit",
            "linproof",
            "workeruid",
            "rateproof",
            "traceaudit",
        ),
        default="grantwatch",
    )
    args = parser.parse_args()
    bundle, output, wheel = [
        p.resolve() for p in (args.bundle, args.output, args.wheel)
    ]
    require(
        all(p.is_relative_to(BASE) for p in (bundle, output, wheel)),
        "Project paths only",
    )
    path = os.environ["PATH"]
    os.environ.clear()
    os.environ.update(
        PATH=path,
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
        SOURCE_DATE_EPOCH=rebuild_wheel.EPOCH,
        PYTHONHASHSEED="1",
        OMP_NUM_THREADS="1",
        OMP_THREAD_LIMIT="1",
        OPENBLAS_NUM_THREADS="1",
    )
    os.umask(0o077)
    with (BASE / ".clean-rehearsal.lock").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd = os.open(bundle, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            output.mkdir()
            rehearse(bundle, output, wheel, args.parent, args.revision)
        finally:
            os.close(fd)


if __name__ == "__main__":
    main()
