"""Descriptive stress test of precision under a changing unsupported fraction."""

import json
import math
from pathlib import Path

from additional_records import RESULTS, missing_support
from check import digest, require
from squad_context import read


def precision(correct, accepted, false, share):
    denominator = (1 - share) * accepted + share * false
    return (1 - share) * correct / denominator if denominator else None


def stress(row, known, unknown):
    good = row["supported"]["correct"] / known
    accepted = good + row["supported"]["wrong"] / known
    false = row["unsupported_false"] / unknown
    pooled = precision(good, accepted, false, unknown / (known + unknown))
    require(
        (pooled is None and row["pooled_precision"] is None)
        or (pooled is not None and math.isclose(pooled, row["pooled_precision"])),
        "Mixture",
    )
    # Use integer counts for the sign of the distance from the 98% target.
    room = (
        100 * row["supported"]["correct"] - 98 * (known - row["supported"]["withheld"])
    ) * unknown
    penalty = 98 * row["unsupported_false"] * known
    boundary = None
    if accepted and room >= 0:
        boundary = room / (room + penalty) if penalty else 1.0
        if penalty:
            require(
                math.isclose(precision(good, accepted, false, boundary), 0.98),
                "Boundary",
            )
    return {
        "limit": boundary,
        "precision": {
            str(p): precision(good, accepted, false, p / 100)
            for p in (0, 1, 5, 10, 20, 40)
        },
        "false_rate": false,
        "coverage_on_supported": accepted,
    }


def report():
    path = RESULTS / "banking-missing.json"
    data = read(path)
    require(len(list(missing_support())) == 38, "Receipt")
    return {
        "adapter": digest(Path(__file__)),
        "source": digest(path),
        "scope": "Post hoc. Only the unsupported share varies. The two conditional populations and their error rates are held fixed. No guarantee or deployment threshold. Null for no proposals or failure at zero. A limit of one is open.",
        "promotion": False,
        "methods": {
            k: stress(v, data["eligible"], data["unsupported"])
            for k, v in data["methods"].items()
        },
    }


if __name__ == "__main__":
    print(json.dumps(report(), allow_nan=False, indent=2, sort_keys=True))
