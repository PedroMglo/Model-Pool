"""Bounded component stress test, no datasets or model weights."""

import json
import math
import sys
from collections import Counter
from pathlib import Path

from check import LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.contracts import Inputs, PoolError
from model_pool_mcp.graph import independently_verify
from model_pool_mcp.native import describe
from model_pool_mcp.policy import fingerprint


def series(n):
    yield [10**9] * (n - 1) + [10**9 - 1]
    yield [(-1) ** i * 10**9 for i in range(n)]
    yield [(i * 15485863) % 2000000001 - 10**9 for i in range(n)]


def run():
    verify()
    accepted = 0
    denied = Counter()
    for n in range(1, 1025):
        for numbers in series(n):
            data = Inputs(values=numbers)
            result = describe(data.values)
            require(
                independently_verify("stats", result, data) == "integer_moments",
                "Verifier",
            )
            accepted += 1
            for key, number in result.items():
                changed = (
                    number + 1 if key == "count" else math.nextafter(number, math.inf)
                )
                try:
                    independently_verify("stats", {**result, key: changed}, data)
                except PoolError as exc:
                    require(exc.code == "verification_conflict", "Wrong reason")
                    denied[key] += 1
                else:
                    raise ValueError(f"Undetected change to {key} at length {n}")
    require(
        accepted == 3072 and len(denied) == 9 and set(denied.values()) == {accepted},
        "Coverage",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "python": sys.version.split()[0],
        "network": network(),
        "accepted": accepted,
        "refused": denied,
        "scope": "Generated component regression only. Three integer lists of each length from 1 to 1024. Count plus one or next representable float towards positive infinity in one field at a time.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
