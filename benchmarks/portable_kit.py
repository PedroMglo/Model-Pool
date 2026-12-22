"""Stage a small relocatable verification kit. No model or dependency copies."""

import argparse
import fcntl
import json
import shutil
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from clean_rehearsal import BASE, inventory
from delivery import read
from offline_trial import ORIGINAL, PINS, ROOT, WHEEL
from textscan_check import RESULTS

STORE = ROOT / "artifacts/store/models"
BUNDLE = BASE / "verified-full-7fdVps/bundle"
REFERENCE = RESULTS / "delivery-workeruid.json"
CANDIDATE = BASE / "v1/clean-workeruid/wheels" / WHEEL


def models():
    files = {}
    for folder in sorted(STORE.iterdir()):
        require(folder.is_dir() and not folder.is_symlink(), "Model folder")
        manifest = folder / "manifest.json"
        m = read(manifest)
        files[str(manifest.relative_to(STORE))] = digest(manifest)
        require(set(m["sha256"]) == set(m["files"]) and m["files"], "Model inventory")
        for filename, sha in m["sha256"].items():
            require(
                not Path(filename).is_absolute() and ".." not in Path(filename).parts,
                "Model path",
            )
            files[str(Path(folder.name) / "snapshot" / filename)] = sha
    return files


def prepare(target):
    verify()
    require(
        target.parent.resolve(strict=True).is_relative_to(BASE.resolve())
        and not target.exists(),
        "Use a fresh project output",
    )
    archive = read(REFERENCE)
    installation = read(RESULTS / "offline-workeruid.json")["installation"]
    require(
        archive["archive"] == digest(CANDIDATE) == installation["candidate"]["wheel"]
        and archive["protocol"] == LOCK,
        "Delivery",
    )
    require(
        digest(ROOT / "artifacts/daily-dist" / WHEEL) == ORIGINAL
        and inventory(BUNDLE) == 130,
        "Baseline and packages",
    )
    require(
        archive["motor_tests"]
        == {p.name: digest(p) for p in (ROOT / "tests").glob("test_*.py")},
        "Suite drift",
    )
    require(digest(HERE / "check.py") == archive["helpers"]["check.py"], "MCP verifier")
    files = {
        "runner.py": HERE / "portable_install.py",
        "probe.py": HERE / "portable_probe.py",
        "check.py": HERE / "check.py",
        "requirements.txt": PINS,
        "baseline/" + WHEEL: ROOT / "artifacts/daily-dist" / WHEEL,
        "candidate/" + WHEEL: CANDIDATE,
        **{
            "suite/tests/" + name: ROOT / "tests" / name
            for name in archive["motor_tests"]
        },
        **{
            "suite/" + name: ROOT / name
            for name in (
                "scripts/make_test_documents.py",
                "scripts/qualify.py",
                "docs/pilot.json",
            )
        },
    }
    target.mkdir(mode=0o700)
    for key, source in files.items():
        dest = target / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        require(source.is_file() and not source.is_symlink(), "Unexpected input")
        shutil.copyfile(source, dest)
        require(digest(source) == digest(dest), "Kit drift")
    manifest = {
        "format": 1,
        "files": {key: digest(target / key) for key in files},
        "model_files": models(),
        "wheel": WHEEL,
        "stdio": installation["candidate"]["stdio"],
        "tests": installation["tests"],
        "delivery": digest(REFERENCE),
        "builder": digest(Path(__file__)),
    }
    with (target / "manifest.json").open("x") as stream:
        print(json.dumps(manifest, sort_keys=True, indent=2), file=stream)
    return digest(target / "manifest.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    with (args.target.parent / ".kit-lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(prepare(args.target))
