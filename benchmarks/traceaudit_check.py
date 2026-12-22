"""Validate installed failure attribution, parity and offline regression."""

import argparse
import json
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from delivery import read
from textscan_check import NETWORK, RESULTS, verify_package

MATRIX = RESULTS / "reuse-traceaudit.json"
SOURCE = RESULTS / "source-traceaudit.json"
PREVIOUS = RESULTS / "source-rateproof.json"
REPORT = RESULTS / "trace-trial.json"
PLAN = HERE / "trace-audit-plan.json"


def check(wheel=None):
    verify()
    plan, trial = read(PLAN), read(REPORT)
    versions = {
        "rateproof": read(PREVIOUS)["wheel"],
        "traceaudit": read(MATRIX)["wheel"],
    }
    require(
        digest(PLAN)
        == "67d665aae010fac336011b7b79fdc578c8fd169595d36ea17b6d64c5c1279534"
        and plan["protocol"] == LOCK
        and plan["network"] == NETWORK
        and plan["wheels"] == versions
        and all(digest(HERE / k) == v for k, v in plan["files"].items()),
        "Frozen trace comparison",
    )
    for tag, sha in versions.items():
        require(
            trial["receipts"][tag]
            == {
                "files": 56,
                "protocol": "2025-11-25",
                "wheel": sha,
                "plan": digest(PLAN),
            },
            "Installation identity",
        )
    rows = trial["outcomes"]
    require(
        len(rows) == 30 and set(rows) == {r[0] for r in plan["cases"]}, "Request set"
    )
    for key, _, code in plan["cases"]:
        pair = rows[key]
        require(set(pair) == set(versions), "Incomplete trace pair")
        old, new = pair["rateproof"], pair["traceaudit"]
        kind = key.split("-")[1]
        phase = "execution" if kind in ("provider", "budget") else "planning"
        require(
            new["phase"] == phase
            and new["code"] == code
            and old["phase"]
            == ("planning" if kind in ("strict", "ambiguous") else "execution")
            and old["code"] == ("ambiguous" if kind == "ambiguous" else code)
            and len(new["payload"]) == 64
            and new["payload"] == old["payload"],
            "Trace or delivery changed",
        )
    require(
        digest(REPORT)
        == "f9af2255a0f7d8fc9aa683b312db32df9399ca6d4b6b56550ee3950ef7ce6e2a",
        "Trial changed",
    )
    return verify_package(
        wheel,
        MATRIX,
        PREVIOUS,
        "2025-11-25",
        685,
        ["daily.py", "graph.py"],
        evaluation_tests=1000,
    ) | {
        "checker": digest(Path(__file__)),
        "trial_adapter": digest(HERE / "trace_trial.py"),
        "paired": digest(REPORT),
        "plan": digest(PLAN),
        "scope_trace": "30 diagnostic requests per wheel and transport. Timing omitted. No model quality claim.",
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
