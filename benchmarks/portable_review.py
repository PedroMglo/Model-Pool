"""Cross-check relocated runs against the clean installation and retained logs."""

import argparse
import json
import re
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from delivery import read
from portable_install import check_kit, checked
from portable_kit import BASE, REFERENCE, RESULTS, ROOT, WHEEL, models

RECEIPT = RESULTS / "portable-workeruid.json"


def encoded(value):
    # Keep booleans distinct from integer counts.
    return json.dumps(value, sort_keys=True)


def validate(result, installation, identity, drill):
    require(
        installation["protocol"] == LOCK and installation["tests"] == 671,
        "Installation",
    )
    for stage in ("baseline", "candidate", "rollback"):
        ref = installation[stage]
        expected = {
            "files": ref["files"],
            "wheel": ref["wheel"],
            "protocol": ref["stdio"]["protocol"],
            "previews": len(ref["stdio"]["preview_only"]),
            "legacy_cli": True,
            "linear_check": stage == "candidate",
        }
        require(encoded(result[stage]) == encoded(expected), "Stage mismatch")
    require(
        result["baseline"] == result["rollback"]
        and result["candidate"]["wheel"] != result["baseline"]["wheel"],
        "Rollback",
    )
    require(
        result["manifest"] == identity
        and result["interrupted"] is drill
        and result["mode"] == ("rollback-drill" if drill else "full")
        and type(result["tests"]) is int
        and result["tests"] == (0 if drill else installation["tests"])
        and result["dependencies"] == installation["dependencies"] == 130
        and result["weights"] == 12
        and result["python"].startswith("3.12.")
        and result["uv"].startswith("uv ")
        and result["network"] == "new namespace, loopback only"
        and encoded(result["isolation"])
        == encoded(
            {
                "home_visible": False,
                "read_only_packages": True,
                "read_only_weights": True,
                "source_fixtures_from_wheel": 3,
            }
        ),
        "Run mismatch",
    )


def controls(kit, runs, installation, identity):
    rejected = []

    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError(f"Undetected change: {name}")

    for drill, key, wrong in [
        (False, "tests", 670),
        (True, "tests", 671),
        (True, "interrupted", False),
        (True, "mode", "full"),
        (False, "manifest", "0" * 64),
        (False, "candidate.wheel", runs[0]["baseline"]["wheel"]),
        (False, "rollback.files", 56),
        (False, "baseline.legacy_cli", False),
        (False, "candidate.protocol", "unknown"),
        (False, "candidate.linear_check", False),
        (False, "isolation.home_visible", True),
        (False, "isolation.read_only_weights", False),
        (False, "network", "unknown"),
        (False, "weights", 11),
        (False, "dependencies", 129),
    ]:
        changed = deepcopy(runs[int(drill)])
        node = changed
        parts = key.split(".")
        for p in parts[:-1]:
            node = node[p]
        node[parts[-1]] = wrong
        reject(
            ("drill." if drill else "full.") + key,
            validate,
            changed,
            installation,
            identity,
            drill,
        )
    reject("manifest", check_kit, kit, "0" * 64)
    reject("path", checked, kit, "../runner.py")
    with tempfile.TemporaryDirectory(dir=kit.parent) as tmp:
        clone = Path(tmp) / "kit"
        shutil.copytree(kit, clone)
        check_kit(clone, identity)
        with (clone / "probe.py").open("a") as f:
            f.write("# changed\n")
        reject("file", check_kit, clone, identity)
        (clone / "extra.py").touch()
        reject("inventory", check_kit, clone, identity)
    return rejected


def review(kit, full, drill):
    verify()
    require(
        all(p.is_relative_to(BASE.resolve()) for p in (kit, full, drill)),
        "Use project evidence",
    )
    ref = read(REFERENCE)
    installation = read(RESULTS / "offline-workeruid.json")["installation"]
    identity = digest(kit / "manifest.json")
    spec = check_kit(kit, identity)
    files = spec["files"]
    require(
        ref["protocol"] == LOCK
        and spec["builder"] == digest(HERE / "portable_kit.py")
        and spec["delivery"] == digest(REFERENCE)
        and spec["tests"] == installation["tests"]
        and spec["stdio"] == installation["candidate"]["stdio"]
        and spec["wheel"] == WHEEL
        and files["requirements.txt"] == installation["pins"]
        and spec["model_files"] == models()
        and len(spec["model_files"]) == 49,
        "Kit inputs",
    )
    expected = {
        "runner.py": digest(HERE / "portable_install.py"),
        "probe.py": digest(HERE / "portable_probe.py"),
        "check.py": digest(HERE / "check.py"),
        "requirements.txt": installation["pins"],
        "baseline/" + WHEEL: installation["baseline"]["wheel"],
        "candidate/" + WHEEL: ref["archive"],
        **{"suite/tests/" + n: h for n, h in ref["motor_tests"].items()},
        **{
            "suite/" + n: digest(ROOT / n)
            for n in (
                "scripts/make_test_documents.py",
                "scripts/qualify.py",
                "docs/pilot.json",
            )
        },
    }
    require(
        files == expected and ref["archive"] == installation["candidate"]["wheel"],
        "Kit contents",
    )
    runs = []
    for folder, stop in [(full, False), (drill, True)]:
        row = read(folder / "result.json")
        validate(row, installation, identity, stop)
        logs = folder / "logs"
        require(read(logs / "rollback.json") == row["baseline"], "Rollback log")
        live = logs / "live.log"
        stopped = logs / "drill.log"
        if stop:
            require(
                not live.exists()
                and stopped.read_text() == "Simulated rejection before live tests.\n",
                "Drill",
            )
        else:
            log = live.read_text()
            require(
                not stopped.exists()
                and re.search(r"Ran 671 tests in [\d.]+s\s+OK\s*$", log)
                and "test_real_weights" in log,
                "Live tests",
            )
        runs.append(row)
    require(
        runs[0]["python"] == runs[1]["python"] and runs[0]["uv"] == runs[1]["uv"],
        "Runtime drift",
    )
    return {
        "protocol": LOCK,
        "checker": digest(Path(__file__)),
        "builder": spec["builder"],
        "delivery": spec["delivery"],
        "runner": files["runner.py"],
        "manifest": identity,
        "staged_files": len(files),
        "model_files_including_manifests": len(spec["model_files"]),
        "full": runs[0],
        "drill": runs[1],
        "rejected": controls(kit, runs, installation, identity),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("kit", "full", "drill"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    report = review(
        *(p.resolve(strict=True) for p in (args.kit, args.full, args.drill))
    )
    if args.create:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        require(encoded(report) == encoded(read(RECEIPT)), "Evidence drift")
        print("Verified", report["manifest"])
