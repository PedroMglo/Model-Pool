"""Offline development stress test. No v1 examples or model weights."""

import asyncio
import json
import math
import os
import random
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

from check import HERE, call, digest, require, server
from m4_transfer import check
from m4_weekly import cli

from model_pool_mcp.policy import fingerprint

SEED = 20261219
POLICY = {"max_seconds": 30, "max_steps": 1, "max_mib": 1024, "max_threads": 1}


def cases():
    rng = random.Random(SEED)
    for period in (4, 7, 12, 24):
        for i in range(64):
            shift = rng.randrange(period)
            slope = rng.uniform(-2, 2) / period
            y = [
                100
                + slope * t
                + 8 * math.sin(2 * math.pi * (t + shift) / period)
                + rng.gauss(0, 1.5)
                for t in range(13 * period)
            ]
            if i % 2:
                for t in range(7 * period, len(y)):
                    y[t] += 25
            yield period, i, y[: 12 * period], y[12 * period :]


def mae(y, yhat):
    return fmean(abs(a - b) for a, b in zip(y, yhat, strict=True))


async def run():
    pin = {
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k) for k in ("check.py", "m4_transfer.py", "m4_weekly.py")
        },
        "scope": "synthetic development only",
        "seed": SEED,
        "policy": POLICY,
        "regimes": "sinusoid, trend, noise, every other series shifts +25 at cycle 8",
        "masks": "one missing observation immediately before the final 6 or 3 cycles, final point missing, or only 2 cycles left",
        "case_seconds": 240,
    }
    t = time.monotonic()
    groups = defaultdict(list)
    costs = []
    peak = traces = errors = audits = 0
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require("forecast_history" in caps["contracts"]["forecast"], "Discovery")
        for period, i, y, target in cases():
            start = time.monotonic()
            scores = {
                "last": mae(target, [y[-1]] * period),
                "seasonal": mae(target, y[-period:]),
            }
            for cycles in (None, 6, 3, 2, 0):
                inputs = {"horizon": period, "period": period}
                if cycles is None:
                    inputs["values"] = y
                else:
                    values = y.copy()
                    values[-cycles * period - 1] = None
                    inputs["forecast_history"] = values
                req = {"capabilities": ["forecast"], "policy": POLICY, "inputs": inputs}
                plan = await call(session, "preview", {"request": req})
                out = await call(session, "analyze", {"request": req})
                if cycles in (0, 2):
                    for reply in (plan, out):
                        require(
                            reply["status"] == "error"
                            and reply["error"]["code"] == "insufficient_data"
                            and not reply["execution"]["steps"],
                            "Expected refusal",
                        )
                    errors += 1
                    continue
                require(
                    plan["status"] == "preview" and not plan["execution"]["steps"],
                    "Preview",
                )
                result = check(out)
                traces += 1
                peak = max(peak, out["execution"]["peak_tree_rss_kib"])
                key = f"tail_{cycles}" if cycles else "complete"
                scores[key] = mae(target, result["forecast"])
                if cycles:
                    require(
                        result["history_window"]["observations"] == cycles * period
                        and plan["planning"]["history_window"]
                        == result["history_window"],
                        "Window",
                    )
                if i == 0 and cycles == 6:
                    for prompt in (
                        "Prevê os próximos valores",
                        "Forecast the next values",
                    ):
                        other = await call(
                            session,
                            "ask",
                            {"instruction": prompt, "inputs": inputs, "policy": POLICY},
                        )
                        require(check(other) == result, "ask parity")
                    require(
                        check(await asyncio.to_thread(cli, req)) == result, "cli parity"
                    )
                    audits += 1
                    traces += 3
            groups["shift" if i % 2 else "stable"].append(scores)
            costs.append(time.monotonic() - start)
    require(
        fingerprint() == pin["engine"]
        and digest(Path(__file__)) == pin["adapter"]
        and max(costs) < pin["case_seconds"],
        "Drift",
    )
    return {
        "receipt": pin,
        "groups": {
            k: {
                "n": len(rows),
                "mae": {name: fmean(r[name] for r in rows) for name in rows[0]},
            }
            for k, rows in groups.items()
        },
        "traces": traces,
        "refusals": errors,
        "parity": audits,
        "peak_kib": peak,
        "case_max": max(costs),
        "seconds": time.monotonic() - t,
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
