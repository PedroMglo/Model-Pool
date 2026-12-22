"""Short-horizon tourism transfer. Only the scorer may parse held-out values."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import m4_inventory as m4
import mobility
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from duo_score import NAMES, PAIR, SINGLE
from horizon_trial import POLICY, save
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/tourism"
PLAN = HERE / "tourism-plan.json"
RECEIPT = ROOT / "sealed.json"
SOURCES = {
    "monthly": {
        "period": 12,
        "count": 366,
        "doi": "10.5281/zenodo.4656096",
        "sha256": "6e434ad8a0ef6acb55ebee0e1d1ffe22707ea4e62c05e091326267f3a5b4a93c",
    },
    "quarterly": {
        "period": 4,
        "count": 427,
        "doi": "10.5281/zenodo.4656093",
        "sha256": "fa16da64f29aa04df447756cb65a5d58f8bc3d860fc22751c76850a3ffb048c3",
    },
}
FIXED = (*NAMES, "history_median")
MODES = (PAIR, SINGLE, "rolling", "phase", *FIXED)


def records(freq, *, score=False):
    spec = SOURCES[freq]
    p = spec["period"]
    path = ROOT / (freq + ".zip")
    require(digest(path) == spec["sha256"], "Unexpected source")
    for i, (key, raw) in enumerate(m4.lines(path, f"tourism_{freq}_dataset.tsf"), 1):
        require(key == f"T{i}", "Unexpected series")
        history, *future = raw.rsplit(",", 2 * p)
        prefix = list(map(float, history.split(",")))[-18 * p :]
        yield key, prefix, list(map(float, future[: p // 2])) if score else None


def screen(freq):
    p = SOURCES[freq]["period"]
    histories = {k: x for k, x, _ in records(freq)}
    require(len(histories) == SOURCES[freq]["count"], "Inventory")
    short = [k for k, x in histories.items() if len(x) < 18 * p]
    grid = {k: x for k, x in histories.items() if k not in short}
    blocks = {b for x in grid.values() for b in m4.blocks(x)}
    matches = set()
    for _, values in m4.lines(m4.M3, "m3_monthly_dataset.tsf"):
        matches.update(
            blocks.intersection(m4.blocks(list(map(float, values.split(",")))))
        )
    for _, x, _ in m4.records(freq):
        matches.update(blocks.intersection(m4.blocks(x)))
    overlap = [k for k, x in grid.items() if not matches.isdisjoint(m4.blocks(x))]
    keys = sorted(set(grid) - set(overlap), key=lambda k: seal([freq, k]))
    return {"short": short, "overlap": overlap, "included": keys}


def pin():
    network()
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "visitor-series", "Consumer")
    prior = json.loads(m4.INDEX.read_text())["archives"]
    require(
        digest(m4.M3) == m4.M3_PIN
        and all(digest(m4.DATA / f"{f}.zip") == prior[f]["sha256"] for f in SOURCES),
        "Earlier inputs",
    )
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "consumer": "visitor-series",
        "machine": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                sorted(os.sched_getaffinity(0)),
                Path("/proc/meminfo").read_text().splitlines()[0],
            ]
        ),
        "sources": SOURCES,
        "credit": "Godahewa, Bergmeir, Webb, Hyndman and Montero-Manso. Tourism Monthly and Quarterly, Monash repository, CC BY 4.0. Short-horizon analysis by Model Pool.",
        "inventory": {f: screen(f) for f in SOURCES},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "tourism_trial.py",
                "tourism_score.py",
                "m4_inventory.py",
                "m4-files.json",
                "mobility.py",
                "duo_score.py",
                "horizon_trial.py",
                "duo_trial.py",
                "check.py",
                "isolation_probe.py",
                "disconnected_trial.py",
                "olm_review.py",
                "paired.py",
            )
        },
        "policy": POLICY,
        "case_seconds": 300,
        "prompts": mobility.PROMPTS,
        "modes": list(MODES),
        "population": "18 complete training years immediately before the final two years. Exclude short series and 12-value exact blocks shared with M3 monthly or same-frequency M4 training. No claim about scaled or correlated series.",
        "comparison": "Predict the first half year of the two-year holdout. Primary mean series sMAPE, zeros together score zero. Secondary raw MAE. Compare permitting pairs with single, rolling, phase and five fixed controls. Descriptive paired bootstrap by series. No promotion or competition score.",
        "audit": "Serial resident stdio per frequency, synthetic warm-up for each method. Rotate arms in hashed series order. Preview and PT/EN ask for every analyze. CLI and critical refusal for the first series. Time analyze round trip alone. Report median, p95 and paired timing differences. Capacity is the highest training observation supplied.",
    }


async def run_batch(p, grid, home):
    private = [str(home), str(ROOT), "visitor_private_354"]
    (home / private[-1]).write_text(private[-1])
    check = mobility.check_output

    def output(out, inputs):
        row = check(out, inputs)
        if inputs["forecast_mode"].startswith("seasonal_"):
            decision = out["result"]["forecast"]["selection"]
            evidence = out["evidence"][0]
            require(
                evidence["location"]["validation_origins"] == decision["origins"]
                and [
                    k["id"]
                    for k in evidence["provenance"]["participants"]
                    if k["weight"]
                ]
                == decision["selected"],
                "Trace",
            )
            row["selection"] = decision
        return row

    rows = {}
    with patch.multiple(mobility, WEEK=p, LIMITS=POLICY, check_output=output):
        async with connect({}, private) as client:
            info = await client.tool("capabilities")
            require(
                all(
                    "history_median"
                    in info["contracts"][c]["forecast_mode"]["seasonal_fixed"]
                    for c in mobility.CAPS
                ),
                "Discovery",
            )
            for j, (key, x) in enumerate(
                {"warmup": list(range(18 * p)), **grid}.items()
            ):
                start = time.monotonic()
                offset = (j - 1) % len(MODES)
                batch = {}
                for mode in MODES[offset:] + MODES[:offset]:
                    settings = (
                        {"forecast_mode": "seasonal_fixed", "forecast_members": [mode]}
                        if mode in FIXED
                        else {"forecast_mode": mode}
                    )
                    inputs = dict(
                        values=x, period=p, horizon=p // 2, capacity=max(x), **settings
                    )
                    batch[mode] = await mobility.measure(
                        client, inputs, j == 1, private
                    )
                if j:
                    rows[key] = {"elapsed": time.monotonic() - start, "results": batch}
                if j % 25 == 0:
                    print(p, j, flush=True)
    return rows


def generate(p, grid):
    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
    ):
        return asyncio.run(run_batch(p, grid, Path(folder)))


def main(action):
    network()
    if action == "probe":
        for p in (12, 4):
            generate(p, {"example": list(range(p)) * 18})
        return
    receipt = pin()
    if action == "pin":
        save(PLAN, receipt)
        return
    require(
        action == "run"
        and receipt == json.loads(PLAN.read_text())
        and not RECEIPT.exists(),
        "Plan drift or duplicate",
    )
    hashes = {}
    for freq, spec in SOURCES.items():
        path = ROOT / f"{freq}.json"
        require(not path.exists(), "Duplicate")
        grid = {k: x for k, x, _ in records(freq)}
        rows = generate(
            spec["period"], {k: grid[k] for k in receipt["inventory"][freq]["included"]}
        )
        save(path, rows)
        hashes[freq] = digest(path)
    network()
    save(RECEIPT, {"plan": digest(PLAN), "hashes": hashes})


if __name__ == "__main__":
    main(sys.argv[1])
