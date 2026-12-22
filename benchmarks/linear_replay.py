"""Exercise the installed verifier directly across rectangular shapes and row orders."""

import json
from fractions import Fraction
from pathlib import Path
from random import Random

from check import HERE, digest, require
from context_migration import check_install
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK

from model_pool_mcp.contracts import Inputs, PoolError
from model_pool_mcp.graph import independently_verify

EMPTY = {"consistent": False, "solution": "EmptySet", "rational_values": None}


def replay():
    wheel = HERE.parent / "artifacts/benchmarks/v1/linproof/1/dist" / WHEEL
    sha = json.loads((HERE / "results/source-linproof.json").read_text())["wheel"]
    require(
        network() == NETWORK and check_install(wheel, sha) == 56, "Installed package"
    )
    rng = Random(1702)
    total = 0
    longest = 0
    for width in range(1, 32):
        for _ in range(4):
            rows = [
                [rng.randint(-5, 5) if i != j else 1 for j in range(width)]
                for i in range(width)
            ]
            point = [rng.randint(-9, 9) for _ in range(width)]
            weights = [rng.choice([-3, -2, 1, 2, 4]) for _ in rows]
            rows.append(
                [
                    sum(a * w for a, w in zip(col, weights, strict=True))
                    for col in zip(*rows, strict=True)
                ]
            )
            last = rows[-1]
            rng.shuffle(rows)
            values = [
                sum(a * v for a, v in zip(row, point, strict=True)) for row in rows
            ]
            try:
                independently_verify(
                    "linear", EMPTY, Inputs(matrix=rows, values=values)
                )
            except PoolError as exc:
                require(exc.code == "verification_conflict", "Wrong rejection")
            else:
                raise ValueError("False contradiction")
            values[next(i for i, row in enumerate(rows) if row is last)] += rng.choice(
                [1, -3, 7]
            )
            details = {}
            method = independently_verify(
                "linear", EMPTY, Inputs(matrix=rows, values=values), details=details
            )
            ids = details["proof_rows"]
            coeffs = list(map(Fraction, details["proof_multipliers"]))
            require(
                method == "rational_contradiction"
                and len(ids) == len(coeffs) > 0
                and all(coeffs),
                "Proof",
            )
            combined = [Fraction() for _ in range(width + 1)]
            for k, weight in zip(ids, coeffs, strict=True):
                for j, a in enumerate([*rows[k], values[k]]):
                    combined[j] += weight * a
            require(combined == [0] * width + [1], "Invalid proof")
            total += 1
            longest = max(longest, len(ids))
    return {
        "scope": "Synthetic verifier-only checks. No solver, selection or automatic qualification.",
        "seed": 1702,
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "network": NETWORK,
        "max_width": 31,
        "max_height": 32,
        "max_rows_in_proof": longest,
        "certified": total,
        "consistent_refusals": total,
    }


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2))
