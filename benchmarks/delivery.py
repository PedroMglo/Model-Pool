"""Link tested wheel contents, source tree, CI and rollback in an offline receipt."""

import argparse
import hashlib
import json
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from rebuild_wheel import payload

ROOT = HERE.parent
PACKAGE = ROOT / "src/model_pool_mcp"
REPORT = HERE / "results/delivery-adaptive.json"
INSTALL = HERE / "results/offline-adaptive.json"
REBUILD = HERE / "results/rebuilt-adaptive.json"
CI = [HERE / "results" / f"ci3{i}-adaptive.json" for i in (11, 12, 13)]


def read(path):
    return json.loads(path.read_text())


def tree(package):
    result = {}
    for path in sorted(package.rglob("*")):
        if "__pycache__" in path.parent.relative_to(package).parts:
            continue
        require(not path.is_symlink(), "Unexpected package symlink")
        if path.is_file():
            result[path.relative_to(package).as_posix()] = digest(path)
    require(result, "Empty package")
    return result


def compare(current, expected):
    return {
        "added": sorted(current.keys() - expected.keys()),
        "missing": sorted(expected.keys() - current.keys()),
        "changed": sorted(
            k for k in current.keys() & expected.keys() if current[k] != expected[k]
        ),
    }


def confirm_wheel(wheel, pin):
    require(
        digest(wheel) in {pin["archive"], pin["rebuilt_archive"]}, "Wheel hash mismatch"
    )
    entries = payload(wheel)
    require(entries == pin["contents"], "Unexpected member content")
    package = {
        k.removeprefix("model_pool_mcp/"): v
        for k, v in entries.items()
        if k.startswith("model_pool_mcp/")
    }
    require(package == pin["package"], "Package content mismatch")


def tested():
    verify()
    report = read(INSTALL)
    full = report["installation"]
    candidate = full["candidate"]
    rebuild = read(REBUILD)
    require(
        full["protocol"] == LOCK
        and full["baseline"] == full["rollback"]
        and full["offline"]
        and full["pins"] == digest(HERE / "local-cpu312.txt")
        and full["tests"] > 0
        and candidate["development"]
        and candidate["legacy_cli"]
        and candidate["stdio"] == read(HERE / "results/stdio-051.json")
        and candidate["wheel"] == rebuild["tested"]
        and rebuild["installation"] == digest(INSTALL)
        and len(rebuild["wheels"]) == 2
        and len(set(rebuild["wheels"])) == 1,
        "Offline installation",
    )
    return candidate, rebuild


def create(folder):
    candidate, rebuild = tested()
    wheel = folder / "wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
    source = folder / "source"
    pin = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "rebuild_wheel.py",
                "offline_trial.py",
                "disconnected_trial.py",
                "wheel_probe.py",
            )
        },
        "archive": candidate["wheel"],
        "rebuilt_archive": rebuild["wheels"][0],
        "contents": payload(wheel),
        "ci": {p.name: digest(p) for p in CI},
        "installation": digest(INSTALL),
        "reconstruction": digest(REBUILD),
        "members": rebuild["entries"],
        "package": tree(source / "src/model_pool_mcp"),
        "pyproject": digest(source / "pyproject.toml"),
        "motor_tests": {
            p.name: digest(p) for p in sorted((source / "tests").glob("test_*.py"))
        },
        "scope": "Development receipt. Local installation, tested source package and motor test files. Reported package version alone cannot establish identity. Does not freeze a release or qualify any measured capability.",
    }
    confirm_wheel(wheel, pin)
    validate(pin)
    return pin


def verify_receipt(pin):
    candidate, rebuild = tested()
    require(
        pin["protocol"] == LOCK
        and pin["adapter"] == digest(Path(__file__))
        and pin["installation"] == digest(INSTALL)
        and pin["reconstruction"] == digest(REBUILD)
        and pin["archive"] == candidate["wheel"]
        and pin["rebuilt_archive"] == rebuild["wheels"][0]
        and pin["members"] == rebuild["entries"] == len(pin["contents"])
        and hashlib.sha256(
            json.dumps(pin["contents"], sort_keys=True).encode()
        ).hexdigest()
        == rebuild["payload"]
        and pin["ci"] == {p.name: digest(p) for p in CI}
        and len(pin["package"]) == candidate["files"]
        and all(
            pin["contents"].get("model_pool_mcp/" + name) == v
            for name, v in pin["package"].items()
        )
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Receipt drift",
    )
    suite = hashlib.sha256(
        json.dumps(pin["motor_tests"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    for path in CI:
        ci = read(path)
        require(
            ci["wheel"] == pin["archive"] and ci["suites"]["tests"]["tests"] == suite,
            "Different tested engine or test suite",
        )


def validate(pin):
    verify_receipt(pin)
    require(
        pin["pyproject"] == digest(ROOT / "pyproject.toml"), "Build definition changed"
    )
    for section, current in (
        ("package", tree(PACKAGE)),
        (
            "motor_tests",
            {p.name: digest(p) for p in (ROOT / "tests").glob("test_*.py")},
        ),
    ):
        differences = compare(current, pin[section])
        counts = {k: len(v) for k, v in differences.items()}
        require(not any(counts.values()), f"Source drift in {section}: {counts}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--installation", type=Path)
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    if args.check:
        pin = read(REPORT)
        validate(pin)
        if args.wheel:
            confirm_wheel(args.wheel, pin)
        print(
            json.dumps(
                {
                    "receipt": digest(REPORT),
                    "matched_package_files": len(pin["package"]),
                    "matched_test_files": len(pin["motor_tests"]),
                    "wheel_checked": bool(args.wheel),
                }
            )
        )
    else:
        require(not args.wheel, "Use --wheel with --check")
        print(json.dumps(create(args.installation), indent=2))


if __name__ == "__main__":
    main()
