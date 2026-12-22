"""Cross-check paired UCI meter windows and the installed rate verifier."""

import argparse
import json
from pathlib import Path
from statistics import median

from check import HERE, LOCK, digest, require, verify
from delivery import read
from textscan_check import NETWORK, RESULTS, verify_package

MATRIX = RESULTS / "reuse-rateproof.json"
SOURCE = RESULTS / "source-rateproof.json"
PREVIOUS = RESULTS / "source-workeruid.json"
REPORT = RESULTS / "rate-trial.json"
PLAN = HERE / "rate-proof-plan.json"


def check(wheel=None):
    verify()
    plan, trial = read(PLAN), read(REPORT)
    versions = {
        "workeruid": read(PREVIOUS)["wheel"],
        "rateproof": read(MATRIX)["wheel"],
    }
    require(
        digest(PLAN)
        == "f70b9d5956d96f007d927d92525b9cad1524cc8ee8146dd24d7c453a1a0adc3e"
        and plan["protocol"] == LOCK
        and plan["network"] == NETWORK
        and plan["wheels"] == versions
        and all(digest(HERE / k) == v for k, v in plan["files"].items()),
        "Frozen trial",
    )
    rows = trial["outcomes"]
    require(
        set(rows) == {f"{site}-{i}" for site in ("tetouan", "steel") for i in range(16)}
        and set(trial["receipts"]) == set(versions),
        "Window coverage",
    )
    for row in rows.values():
        require(set(row) == set(versions), "Pair missing")
        old, new = row["workeruid"], row["rateproof"]
        require(
            set(old) == {"estimate", "critical", "standard"}
            and set(new) == set(old) | {"proof"}
            and old["estimate"] == new["estimate"]
            and len(new["estimate"]) == len(new["proof"]) == 64,
            "Proof or parity",
        )
    for tag, sha in versions.items():
        rec = trial["receipts"][tag]
        require(
            rec["files"] == 56
            and rec["plan"] == digest(PLAN)
            and rec["protocol"] == "2025-11-25"
            and rec["wheel"] == sha,
            "Installed package",
        )
        for mode in ("standard", "critical"):
            times = [row[tag][mode] for row in rows.values()]
            require(
                0 < min(times) <= max(times) <= plan["policy"]["max_seconds"]
                and median(times) == rec["median_seconds"][mode],
                "Cost",
            )
    require(
        digest(REPORT)
        == "0660779fb143a9e398ed1a50f5db4c464b3e79017f085c53e5c772978bbf7111",
        "Trial changed",
    )
    return verify_package(
        wheel,
        MATRIX,
        PREVIOUS,
        "2025-11-25",
        680,
        ["daily.py", "graph.py"],
        evaluation_tests=992,
    ) | {
        "checker": digest(Path(__file__)),
        "trial_adapter": digest(HERE / "rate_trial.py"),
        "paired": digest(REPORT),
        "scope_rate": "32 reused UCI meter windows. Both languages over stdio, two CLI checks. Conditional numerical verification only.",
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
