"""Recheck immutable team receipts against their original and current indices."""

import json
import sys
from pathlib import Path

import fitcost
import team_value
from check import HERE, LOCK, digest, require

ARCHIVE = HERE / "archive/teams"
INDEX = ARCHIVE / "results/ledger.json"
CURRENT = HERE / "results/ledger.json"


def audit():
    prior = fitcost.read(fitcost.SOURCE)
    original = fitcost.read(INDEX)
    current = fitcost.read(CURRENT)
    require(
        prior["ledger"] == digest(INDEX)
        and original["protocol"] == current["protocol"] == LOCK
        and set(original["records"]) <= set(current["records"]),
        "Lost or modified record",
    )
    require(
        all(
            method["record"] in original["records"]
            for g in prior["groups"]
            for method in g["methods"].values()
        ),
        "Unknown historical method",
    )
    # Recompute every metric from the live ledger. Its index hash alone must change.
    result = team_value.score()
    require(result == {**prior, "ledger": digest(CURRENT)}, "Changed team evaluation")
    return {
        "original": prior["ledger"],
        "current": result["ledger"],
        "preserved": len(original["records"]),
        "groups": len(result["groups"]),
    }


def selection(wheel):
    audit()
    # The pinned adapter resolves its ledger relative to HERE. All prediction,
    # wheel and experiment paths remain the ones captured at import time.
    previous = fitcost.HERE
    try:
        fitcost.HERE = ARCHIVE
        return fitcost.score(wheel)
    finally:
        fitcost.HERE = previous


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(json.dumps(audit()))
    elif len(sys.argv) == 2:
        print(json.dumps(selection(Path(sys.argv[1])), indent=2, allow_nan=False))
    else:
        raise ValueError("Optional path to the historical wheel")
