"""Run the pinned installation trial with a private reflink of a previous uv cache."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import disconnected_trial as disconnected
import offline_trial as trial
from check import HERE, digest, require

BASE = HERE.parent / "artifacts/benchmarks"


def check(bundle, seed, receipt, parent):
    disconnected.network()
    seed = seed.resolve(strict=True)
    require(
        seed.parent == BASE.resolve() and seed.name.startswith("offline-full-"),
        "Project seed",
    )
    cache = seed / "cache"
    require(cache.is_dir() and not cache.is_symlink(), "Missing cache")
    prior = json.loads(receipt.read_bytes())["installation"]
    require(
        prior["pins"] == digest(trial.PINS)
        and prior["baseline"] == prior["rollback"]
        and prior["offline"]
        and prior["adapter"] == digest(Path(trial.__file__))
        and prior["candidate"]["wheel"] == digest(seed / "wheels" / trial.WHEEL)
        and all(
            json.loads((seed / f"{key}.json").read_bytes()) == prior[key]
            for key in ("baseline", "candidate", "rollback")
        ),
        "Seed provenance",
    )
    for item in cache.rglob("*"):
        if item.is_symlink():
            require(
                not item.readlink().is_absolute()
                and item.resolve().is_relative_to(cache),
                "External cache reference",
            )

    class WarmFolder:
        @staticmethod
        def mkdtemp(**kwargs):
            folder = Path(tempfile.mkdtemp(**kwargs))
            subprocess.run(
                ["cp", "-a", "--reflink=always", cache, folder / "cache"],
                timeout=180,
                check=True,
            )
            return str(folder)

    # Scope the alternate folder factory to the historical trial module. Keep
    # uv's hash checks, isolated venv, wheel probes and rollback unchanged.
    with patch.object(trial, "tempfile", WarmFolder):
        out = disconnected.check(bundle, parent)
    out["cache_seed"] = {
        "method": "private_reflink",
        "receipt": digest(receipt),
        "adapter": digest(Path(__file__)),
        "dependencies": prior["dependencies"],
    }
    return out


if __name__ == "__main__":
    if len(sys.argv) == 4:
        parent = Path("/proc/self/ns/net").stat().st_ino
        subprocess.run(
            [
                "unshare",
                "--map-current-user",
                "--net",
                sys.executable,
                str(Path(__file__).resolve()),
                *sys.argv[1:],
                str(parent),
            ],
            check=True,
        )
    elif len(sys.argv) == 5:
        print(json.dumps(check(*map(Path, sys.argv[1:4]), int(sys.argv[4])), indent=2))
    else:
        raise SystemExit(2)
