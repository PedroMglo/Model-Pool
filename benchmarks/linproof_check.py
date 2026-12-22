"""Verify the paired Q02 linear-system replay on the old and new packages."""

import argparse
import json
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from delivery import read
from textscan_check import NETWORK, RESULTS, verify_package

MATRIX = RESULTS / "reuse-linproof.json"
SOURCE = RESULTS / "source-linproof.json"
PREVIOUS = RESULTS / "source-pairlimit.json"
BASELINE = RESULTS / "linear-pairlimit.json"
REPORT = RESULTS / "linear-linproof.json"


def check(wheel=None):
    verify()
    old, new = read(BASELINE), read(REPORT)
    scope = read(HERE / "matrix-proof-plan.json")
    for prior, report, source in (
        (True, old, read(PREVIOUS)),
        (False, new, read(MATRIX)),
    ):
        require(
            report["adapter"] == digest(HERE / "linear_balance.py")
            and report["wheel"] == source["wheel"]
            and report["lock"] == LOCK
            and report["isolation"] == NETWORK
            and report["protocol"] == "2025-11-25"
            and report["suite"] == digest(HERE / "matrix_proof.py") == scope["adapter"]
            and report["source"]
            == digest(RESULTS / "q02-online.json")
            == scope["source"]
            and report["partition"] == scope["partition"]
            and report["parse_fault"] == ("ok" if prior else "abstain")
            and report["policy"]
            == {
                "risk": "critical",
                "max_steps": 2,
                "max_mib": 1024,
                "max_threads": 1,
                "max_seconds": 30,
                "include_intermediate": True,
            },
            "Trial identity",
        )
        outcomes = report["outcomes"]
        require(
            set(outcomes) == {f"{i}-{j}" for i in range(23) for j in (0, 1)},
            "Incomplete panels",
        )
        for key, row in outcomes.items():
            require(
                set(row) == {"ms", "interfaces", "proof"}
                and row["interfaces"] == ["mcp", "cli", "pt", "en"]
                and len(row["ms"]) == 4
                and all(0 < t <= 31000 for t in row["ms"]),
                "Trial records",
            )
            if key.endswith("-0"):
                require(
                    row["proof"] == old["outcomes"][key]["proof"]
                    and len(row["proof"]) == 64,
                    "Point changed",
                )
            elif prior:
                require(row["proof"] == "abstain", "Baseline refusal")
            else:
                require(
                    len(row["proof"]) == 64
                    and row["proof"] != outcomes[key[:-1] + "0"]["proof"],
                    "Missing contradiction",
                )
    return verify_package(
        wheel,
        MATRIX,
        PREVIOUS,
        new["protocol"],
        667,
        ["daily.py", "decisions.py", "graph.py"],
        evaluation_tests=979,
    ) | {
        "linear_checker": digest(Path(__file__)),
        "trial": digest(HERE / "linear_balance.py"),
        "reference": digest(BASELINE),
        "replay": digest(REPORT),
        "scope_plan": digest(HERE / "matrix-proof-plan.json"),
        "report_count": 23,
        "interfaces": ["mcp", "cli", "pt", "en"],
        "accepted_unique_per_package": 92,
        "newly_certified_inconsistencies": 92,
        "simulated_parse_error": "previously accepted, now refused",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    require(not args.create or args.wheel, "Expected candidate wheel")
    report = check(args.wheel)
    if args.create:
        print(json.dumps(report, indent=2))
    else:
        require(report == read(SOURCE), "Receipt changed")
        print("Verified", report["wheel"])
