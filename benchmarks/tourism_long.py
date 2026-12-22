"""Two-year forecast from a single origin. This runner never parses the targets."""

import asyncio
import json
import os
import sys
import time
from unittest.mock import patch

import mobility
import tourism_trial as old
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import POLICY, save
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = old.ROOT.parent / "tourism-long"
PLAN = HERE / "tourism-long-plan.json"
DONE = ROOT / "sealed.json"
DIRECT = "rolling_direct"
MODES = (*old.MODES, DIRECT)
N = 12
SECONDS = 300


def pin():
    network()
    verify()
    prior = json.loads(old.PLAN.read_bytes())
    require(
        os.environ["MODEL_POOL_CONSUMER"] == prior["consumer"]
        and prior["sources"] == old.SOURCES
        and prior["lock"] == LOCK
        and prior["modes"] == list(old.MODES)
        and all(digest(HERE / f) == h for f, h in prior["helpers"].items())
        and all(
            digest(old.ROOT / (f + ".zip")) == spec["sha256"]
            for f, spec in old.SOURCES.items()
        ),
        "Pilot changed",
    )
    return {
        "protocol": LOCK,
        "pilot": digest(old.PLAN),
        "engine": fingerprint(),
        "wheel": json.loads((HERE / "results/rebuilt-compound.json").read_bytes())[
            "tested"
        ],
        "helpers": {
            k: digest(HERE / k)
            for k in ("tourism_long.py", "tourism_long_score.py", "tourism_audit.py")
        },
        "credit": prior["credit"].replace("Short-horizon", "Two-year"),
        "sources": old.SOURCES,
        "subset": {f: prior["inventory"][f]["included"][:N] for f in old.SOURCES},
        "modes": list(MODES),
        "case_seconds": SECONDS,
        "policy": POLICY,
        "sample": "First 12 in prior hashed order per frequency. Known first six months. Small engineering pilot only, no promotion.",
        "inputs": "Same 18 training years. Four half-year rounds, shifting the input by own point projections only, never actuals. Constant training maximum as capacity. Direct rolling predicts 2 years at once. No interpretation of recursive bands as calibrated uncertainty.",
        "metric": "Primary mean sMAPE per series over months 7-24 vs single and direct rolling. Secondary all 24 months and each half, descriptive paired 95% resampling by series. No pooling frequencies. Include all controls and total service seconds, count participant switches.",
        "parity": "All calls preview, analyze, ask PT/EN. First segment of first series per arm per frequency also critical refusal and CLI. Synthetic warmup, rotated order. No retries.",
    }


def request(history, mode, period, cap):
    require(len(history) == 18 * period, "Length")
    settings = (
        {"forecast_mode": "seasonal_fixed", "forecast_members": [mode]}
        if mode in old.FIXED
        else {"forecast_mode": "rolling" if mode == DIRECT else mode}
    )
    return dict(
        values=history,
        period=period,
        capacity=cap,
        horizon=period * 2 if mode == DIRECT else period // 2,
        **settings,
    )


def advance(history, point):
    return history[len(point) :] + point


async def run_series(client, p, initial, j, private):
    start = time.monotonic()
    out = {}
    offset = j % len(MODES)
    for mode in MODES[offset:] + MODES[:offset]:
        history = initial
        steps = []
        for i in range(1 if mode == DIRECT else 4):
            inputs = request(history, mode, p, max(initial))
            row = await mobility.measure(client, inputs, j == 0 and i == 0, private)
            row["input"] = seal(inputs)
            steps.append(row)
            history = advance(history, row["point"])
        out[mode] = steps
    elapsed = time.monotonic() - start
    require(elapsed <= SECONDS, "Case budget")
    return {"results": out, "seconds": elapsed}


async def run(freq, keys):
    p = old.SOURCES[freq]["period"]
    private = [str(ROOT), str(old.ROOT), os.environ["MODEL_POOL_HOME"]]
    grid = {k: x for k, x, _ in old.records(freq) if k in keys} if keys else {}
    base = mobility.check_output

    def output(out, inputs):
        row = base(out, inputs)
        if inputs["forecast_mode"].startswith("seasonal_"):
            selected = out["result"]["forecast"]["selection"]["selected"]
            require(
                selected
                == [
                    x["id"]
                    for x in out["evidence"][0]["provenance"]["participants"]
                    if x["weight"]
                ],
                "Participants",
            )
            row["selected"] = selected
        return row

    with patch.multiple(mobility, WEEK=p, LIMITS=POLICY, check_output=output):
        async with connect({}, private) as client:
            info = await client.tool("capabilities")
            require(all(k in info["contracts"] for k in mobility.CAPS), "Discovery")
            await run_series(client, p, list(range(18 * p)), -1 if keys else 0, private)
            for j, key in enumerate(keys):
                async with asyncio.timeout(SECONDS):
                    row = await run_series(client, p, grid[key], j, private)
                save(ROOT / f"{freq}-{key}.json", row)
                print(freq, j + 1, round(row["seconds"], 2), flush=True)


def main(action):
    network()
    if action == "probe":
        for freq in old.SOURCES:
            asyncio.run(run(freq, []))
        return
    plan = pin()
    if action == "pin":
        save(PLAN, plan)
        return
    require(action == "run" and plan == json.loads(PLAN.read_bytes()), "Invalid plan")
    save(ROOT / "started.json", {"plan": digest(PLAN)})
    hashes = {}
    for freq, keys in plan["subset"].items():
        asyncio.run(run(freq, keys))
        for k in keys:
            name = f"{freq}-{k}.json"
            hashes[name] = digest(ROOT / name)
    network()
    save(DONE, {"plan": digest(PLAN), "hashes": hashes})


if __name__ == "__main__":
    main(sys.argv[1])
