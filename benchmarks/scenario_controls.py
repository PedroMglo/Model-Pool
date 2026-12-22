"""Synthetic unit and neutrality controls. Does not read external examples."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, digest, require, server, verify
from context_review import predict
from context_scale import restore


def cases():
    # The first maximum is separated from the final sequence by a gap.
    # Inversion must use the full history, forecasting only the last segment.
    for offset, unit in [(-20, 2), (0, 0.125), (100, 4), (2500, 16)]:
        history = [offset + 8 * unit, None] + [
            offset + unit * (i % 5) for i in range(28)
        ]
        for low, high in [(-4, -1), (2, 3), (10, 12), (4, 4)]:
            yield (
                history,
                [12.5 * low, 12.5 * high],
                [offset + low * unit, offset + high * unit],
            )


async def run():
    from model_pool_mcp.policy import fingerprint

    verify()
    files = (
        "context_review.py",
        "context_scale.py",
        "check.py",
        "m4_transfer.py",
        "m4_weekly.py",
    )
    pin = {
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {name: digest(HERE / name) for name in files},
    }
    count = shifted = disjoint = 0
    async with server() as (session, _):
        for history, levels, expected in cases():
            bounds = restore(history, levels)
            require(bounds == expected, "Conversion")
            result = await predict(session, history, 28, bounds, True)
            predictions = result["predictions"]
            y = predictions["history"]
            require(len(y) == 30 and predictions["neutral"] == y, "Neutral control")
            a, b = expected
            for name, lo, hi in [
                ("supplied", a, b),
                ("contradictory", 2 * b - a, 3 * b - 2 * a),
            ]:
                clipped = [min(hi, max(lo, value)) for value in y]
                require(predictions[name] == clipped, "Projection")
            shifted += int(predictions["supplied"] != y)
            disjoint += int(predictions["supplied"] != predictions["contradictory"])
            count += 1
    require(pin["engine"] == fingerprint(), "Drift")
    return {
        "receipt": pin,
        "cases": count,
        "changed": shifted,
        "distinct_projections": disjoint,
        "parity": count,
        "traces": 7 * count,
        "scope": "Synthetic projection controls only. No test cases or forecast scores.",
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
