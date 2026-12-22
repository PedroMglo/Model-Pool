"""Verify the critical text comparison and its installed regression matrix."""

import argparse
import json
from pathlib import Path
from statistics import median

from check import HERE, LOCK, digest, require, verify
from delivery import PACKAGE, ROOT, compare, read, tree
from rebuild_wheel import payload
from reuse_check import RESULTS, suite_hash

MATRIX = RESULTS / "reuse-textscan.json"
SOURCE = RESULTS / "source-textscan.json"
REPORT = RESULTS / "text-recount.json"
PLAN = HERE / "text-recount-plan.json"
PREVIOUS = RESULTS / "source-grantwatch.json"
NETWORK = {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}


def verify_cases(report, plan):
    rows = report["batches"]
    keys = {
        f"{corpus}-{lang}-{i}-{mode}"
        for corpus in ("flores", "tatoeba")
        for lang in ("pt", "en")
        for i in range(16)
        for mode in ("hit", "miss")
    }
    require(
        keys == rows.keys() == plan["cases"].keys()
        and report["sources"] == {"tatoeba": 64, "flores": 64}
        and report["calls"]
        == {"analyze": 256, "preview": 256, "ask_pt": 128, "ask_en": 128, "cli": 8}
        and report["critical_results"] == 784,
        "Missing calls",
    )
    for key, r in rows.items():
        corpus, _, i, mode = key.split("-")
        n = plan["sources"][corpus]["rows"]
        require(
            r["lines"] == n * (int(i) + 1) // 16 - n * int(i) // 16
            and (r["matches"] == 0 if mode == "miss" else 0 < r["matches"] <= 500),
            "Missing text",
        )
    for mode in ("critical", "standard"):
        times = [r["seconds"][mode] for r in rows.values()]
        cost = report["seconds"][mode]
        require(
            0 < min(times) <= max(times) <= plan["policy"]["max_seconds"]
            and median(times) == cost["median"]
            and abs(sum(times) - cost["total"]) < 1e-8,
            "Text costs",
        )


def check(wheel=None):
    verify()
    matrix, plan, report, previous = map(read, (MATRIX, PLAN, REPORT, PREVIOUS))
    require(
        digest(PLAN)
        == "0cb9f3a49462f53f0244b1ce9c3c04240fb5b0314d6d75f0c400a93caf7be6e9"
        == report["plan"]
        and digest(REPORT)
        == "b311c76d91c5443e778013c8e1c163be386eb8616f0aa9416ef4c4abd61241d4"
        and matrix["protocol"] == plan["lock"] == LOCK
        and matrix["wheel"] == plan["wheel"] != previous["wheel"]
        and matrix["isolation"] == plan["network"] == NETWORK
        and matrix["seeds"] == [1, 877]
        and matrix["adapter"] == digest(HERE / "reuse_validation.py")
        and all(digest(HERE / k) == v for k, v in plan["programs"].items()),
        "Text comparison identity",
    )
    verify_cases(report, plan)
    return verify_package(
        wheel,
        MATRIX,
        PREVIOUS,
        report["protocol"],
        634,
        ["contracts.py", "daily.py", "graph.py"],
    ) | {"trial": digest(REPORT), "plan": digest(PLAN)}


def verify_package(
    wheel, matrix_path, previous_path, protocol, total, changed, *, evaluation_tests=969
):
    matrix, previous = map(read, (matrix_path, previous_path))
    require(
        matrix["protocol"] == LOCK
        and matrix["isolation"] == NETWORK
        and matrix["seeds"] == [1, 877]
        and matrix["adapter"] == digest(HERE / "reuse_validation.py")
        and matrix["wheel"] != previous["wheel"],
        "Regression identity",
    )
    tests, bench = suite_hash("tests"), suite_hash("benchmarks")
    profiles = matrix["profiles"]
    require(set(profiles) == {"ci311", "ci312", "ci313", "full"}, "Regression profiles")
    for name, row in profiles.items():
        suite = row["suites"]["tests"]
        skipped = 0 if name == "full" else 7
        require(
            row["wheel"] == matrix["wheel"]
            and suite["tests"] == tests
            and len(suite["skipped"]) == skipped
            and suite["ran"] == suite["passed"] + skipped == total,
            "Engine tests",
        )
        if name != "full":
            ev = row["suites"]["benchmarks"]
            require(
                row["python"].startswith(f"3.{name[3:]}.")
                and row["adapter"] == digest(HERE / "ci_matrix.py")
                and ev["tests"] == bench
                and ev["ran"] == ev["passed"] == evaluation_tests
                and not ev["skipped"],
                "Evaluation suite",
            )
    require(
        profiles["full"]["stdio"] == read(RESULTS / "stdio-051.json")
        and protocol == profiles["full"]["stdio"]["protocol"],
        "Transport regression",
    )
    package = tree(PACKAGE)
    changes = compare(package, previous["package"])
    require(
        changes
        == {
            "added": [],
            "missing": [],
            "changed": changed,
        }
        and digest(ROOT / "pyproject.toml") == previous["pyproject"],
        "Unexpected source change",
    )
    if wheel:
        require(
            digest(wheel) == matrix["wheel"]
            and {
                k.removeprefix("model_pool_mcp/"): v
                for k, v in payload(wheel).items()
                if k.startswith("model_pool_mcp/")
            }
            == package,
            "Wrong tested wheel",
        )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "wheel": matrix["wheel"],
        "package": package,
        "pyproject": previous["pyproject"],
        "previous": digest(previous_path),
        "changes": changes,
        "tests": tests,
        "benchmarks": bench,
        "matrix": digest(matrix_path),
        "scope": "Offline regression on local project dependencies and a new package. Separate receipt required for the clean trial.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    require(not args.create or args.wheel, "Expected candidate wheel")
    receipt = check(args.wheel)
    if args.create:
        print(json.dumps(receipt, indent=2))
    else:
        require(receipt == read(SOURCE), "Receipt changed")
        print("Verified", receipt["wheel"])
