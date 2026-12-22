"""Diagnostic only. Controlled invalid inputs, equal and differing total prices."""

import asyncio
import json
import os
import sys
import tempfile
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from check import HERE, call, digest, require, server

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

sys.path.insert(0, str(HERE.parent))
from examples.offline_quotes import compare_quotes

EXPECTED = {
    "normal": "ok",
    "missing": "coverage_conflict",
    "duplicate": "identity_conflict",
    "foreign": "incomparable_items",
    "currency": "incomparable_items",
    "tie": "tie",
    "negative": "invalid_price",
    "invalid": "invalid_number",
}


def fixture(rows, mode, reverse):
    items = [f"unit-{i}" for i in range(rows)]
    left = [[x, "EUR", f"{i + 1}.01"] for i, x in enumerate(items)]
    right = [row[:] for row in reversed(left)]
    if mode != "tie":
        right[0][2] = "0.01"
    if mode == "missing":
        right.pop()
    elif mode == "duplicate":
        right[0][0] = right[1][0]
    elif mode == "foreign":
        right[0][0] = "outside"
    elif mode == "currency":
        right[0][1] = "USD"
    elif mode == "negative":
        right[0][2] = "-0.01"
    elif mode == "invalid":
        right[0][2] = "null"
    return items, ([right, left] if reverse else [left, right])


async def run():
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td, MODEL_POOL_CONSUMER="quotes"),
    ):
        start = time.monotonic()
        pin = fingerprint()
        counts = Counter()
        accepted = verified = audits = 0
        async with server() as (session, _):
            for mode, expected in EXPECTED.items():
                for n in (2, 7, 32, 90, 101, 128, 255, 1000):
                    items, tables = fixture(n, mode, n % 2)
                    tokens = []
                    try:
                        for i, table in enumerate(tables):
                            path = Path(td) / f"input{i}.csv"
                            path.write_text(
                                "item,currency,price\n"
                                + "".join(",".join(r) + "\n" for r in table)
                            )
                            tokens.append(grant(path)["file_ref"])
                        out = await compare_quotes(session, items, tokens, "EUR")
                        require(
                            all(
                                t not in json.dumps(out) for t in [td, *tokens, *items]
                            ),
                            "Disclosed marker",
                        )
                        if mode == "normal":
                            cents = 100 * n * (n - 1) // 2 + n
                            require(
                                out["status"] == "ok"
                                and out["quote"] == 1 - n % 2
                                and Decimal(out["price"]) * 100 == cents,
                                "Invalid decision",
                            )
                            accepted += 1
                            verified += (
                                all(
                                    t["method"] == "integer_table_recount"
                                    for t in out["trace"]
                                )
                                and len(out["trace"]) == 2
                            )
                            for q in [
                                "Calcula as estatísticas",
                                "Calculate statistics",
                            ]:
                                answer = await call(
                                    session,
                                    "ask",
                                    {
                                        "instruction": q,
                                        "file_ref": tokens[out["quote"]],
                                        "inputs": {
                                            "table_summary": {
                                                "sum_column": "price",
                                                "expected_matches": n,
                                                "unique_by": "item",
                                            }
                                        },
                                        "policy": {"risk": "critical", "max_steps": 2},
                                    },
                                )
                                require(
                                    answer["status"] == "ok"
                                    and Decimal(answer["result"]["groups"][0]["sum"])
                                    * 100
                                    == cents
                                    and answer["result"]["verification"]["verified"]
                                    and answer["execution"]["models_loaded"]
                                    == answer["execution"]["generative_calls"]
                                    == 0,
                                    "Parity",
                                )
                                audits += 1
                        else:
                            require(
                                out["status"] == "abstain"
                                and out["reason"] == expected
                                and "price" not in out
                                and "quote" not in out,
                                "Unsafe acceptance",
                            )
                        counts[mode] += 1
                    finally:
                        for token in tokens:
                            revoke(token)
        require(pin == fingerprint() and verified == accepted, "Integrity")
        return {
            "adapter": digest(Path(__file__)),
            "engine": pin,
            "consumer": digest(HERE.parent / "examples/offline_quotes.py"),
            "cases": counts,
            "accepted": accepted,
            "verified": verified,
            "refused": sum(counts.values()) - accepted,
            "pt_en_checks": audits,
            "elapsed": time.monotonic() - start,
            "scope": "Generated local fixtures only. Counts and uniqueness checked by the engine. Membership, currency, sign and tie checks belong to the consumer.",
        }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
