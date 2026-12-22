"""Freeze a six-month transfer before any measured comparison is scored."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import mobility
import duo_trial as pt
from collections import Counter
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/eu26"
WORK = ROOT / "predictions"
PLAN = HERE / "eu26-plan.json"
DESIGN = HERE / "eu26-design.json"
SPEC = json.loads(DESIGN.read_text())
HASHES = {
    "milk": "345c3eacfa030309b96a40287cd2b0e1e2ae7c2c29e3cd0faf21532b8a5a24a5",
    "consumption": "93a0956a8a3f5e6e733d723abd4b0ece07631c380ea6efc783373b5d093a1ccc",
    "labour": "9e1c5db55fb1da7df2c7085ddaaa3313fb4a52f6bb25ab953dcd33bc2075b3e7",
}
FIXED = ("fixed_single", "fixed_pair")
MODES = [*pt.MODES, *FIXED]
POLICY = pt.POLICY
WORKERS = 8


def extract(data, spec):
    filters = {**spec["filters"], spec["axis"]: spec["primary"]}
    del filters["geo"]
    keys, shape = data["id"], data["size"]
    indices = {k: data["dimension"][k]["category"]["index"] for k in keys}
    require(
        keys[-2:] == ["geo", "time"]
        and len(set(keys)) == len(keys) == len(shape) == len(filters) + 2
        and all(indices[k] == {v: 0} for k, v in filters.items())
        and set(indices["geo"]) == set(SPEC["cohort"])
        and all(
            sorted(indices[k].values()) == list(range(n))
            for k, n in zip(keys, shape, strict=True)
        ),
        "Dimensions",
    )
    p = 12 if filters["freq"] == "M" else 4
    labels = [
        f"{y}-{i:02d}" if p == 12 else f"{y}-Q{i}"
        for y in range(2000, 2026)
        for i in range(1, p + 1)
    ]
    dates = [indices["time"][label] for label in labels]
    require(dates == list(range(dates[0], dates[0] + 26 * p)), "Calendar")
    series = {}
    inventory = {}
    for code in SPEC["cohort"]:
        cells = [str(indices["geo"][code] * shape[-1] + j) for j in dates]
        seq = [data["value"].get(k) for k in cells]
        flags = Counter(data.get("status", {}).get(k) for k in cells)
        flags.pop(None, None)
        require(all(set(s) <= set("ndcebp") for s in flags), "Unexpected status")
        missing = seq.count(None)
        included = not missing and not any(set(s) & set("nc") for s in flags)
        inventory[code] = {
            "missing": missing,
            "flags": dict(flags),
            "included": included,
        }
        if included:
            require(
                all(
                    type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 1e9
                    for v in seq
                ),
                "Values",
            )
            series[code] = seq
    return p, inventory, series


def pin():
    network()
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "pair-eu26", "Consumer")
    grid, inventory = {}, {}
    for source, expected in HASHES.items():
        path = ROOT / f"{source}.json"
        require(digest(path) == expected, "Snapshot")
        p, inventory[source], seq = extract(
            json.loads(path.read_text()), pt.SOURCES[source]
        )
        for k, values in seq.items():
            grid[source + "-" + k] = (p, values)
    return grid, {
        "lock": LOCK,
        "engine": fingerprint(),
        "consumer": "pair-eu26",
        "sources": HASHES,
        "design": SPEC,
        "credit": "Eurostat, 19 Dec 2026. Selection and analysis by Model Pool. https://ec.europa.eu/eurostat/help/copyright-notice",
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
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "eu26_trial.py",
                "eu26_score.py",
                "eu26-design.json",
                "duo_freeze.py",
                "duo_trial.py",
                "duo_score.py",
                "check.py",
                "mobility.py",
                "horizon_trial.py",
                "horizon_score.py",
                "isolation_probe.py",
                "disconnected_trial.py",
                "olm_review.py",
                "paired.py",
            )
        },
        "inventory": inventory,
        "modes": MODES,
        "policy": POLICY,
        "case_seconds": 300,
        "workers": WORKERS,
        "prompts": mobility.PROMPTS,
        "audit": "Separate stdio store per series, rotate order. Discovery, preview, analyze, ask PT/EN every time. First and last origins also CLI and critical refusal. Cost for analyze only, subject to concurrent load.",
    }


async def generate(name, p, seq, home, probe):
    private = [str(home), str(ROOT), "eu26_private_121"]
    (home / private[-1]).write_text(private[-1])
    start = time.monotonic()
    rows = []
    source = name.split("-")[0]
    frozen = dict(zip(FIXED, SPEC["fixed"][source], strict=True))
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
                "Selection trace",
            )
            row["selection"] = decision
        return row

    with patch.multiple(mobility, WEEK=p, LIMITS=POLICY, check_output=output):
        async with connect({}, private) as client:
            info = await client.tool("capabilities")
            require(
                all(
                    {*pt.MODES, "seasonal_fixed"}
                    <= set(info["contracts"][c]["forecast_mode"])
                    for c in mobility.CAPS
                ),
                "Discovery",
            )
            for j in range(1 if probe else 16):
                t = 18 * p + j * p // 2
                offset = j % len(MODES)
                batch = {}
                for mode in MODES[offset:] + MODES[:offset]:
                    inputs = {
                        "values": seq[t - 18 * p : t],
                        "forecast_mode": mode,
                        "period": p,
                        "horizon": p // 2,
                        "capacity": max(seq[: 18 * p]),
                    }
                    if mode in frozen:
                        inputs.update(
                            forecast_mode="seasonal_fixed",
                            forecast_members=frozen[mode].split("+"),
                        )
                    batch[mode] = await mobility.measure(
                        client, inputs, j in (0, 15), private
                    )
                rows.append(
                    {"t": t, "results": batch, "elapsed": time.monotonic() - start}
                )
                if j % 5 == 0:
                    print(name, j, flush=True)
                start = time.monotonic()
    return rows


def worker(item):
    name, (p, seq) = item
    path = WORK / (name + ".json")
    if path.exists():
        return name, digest(path)
    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
    ):
        rows = asyncio.run(generate(name, p, seq, Path(folder), False))
    save(path, rows)
    return name, digest(path)


def main(action):
    if action == "probe":
        with (
            tempfile.TemporaryDirectory(dir=ROOT) as folder,
            patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
        ):
            asyncio.run(
                generate(
                    "milk-probe", 4, [i * i % 11 for i in range(72)], Path(folder), True
                )
            )
        return
    start = time.monotonic()
    grid, receipt = pin()
    if action == "pin":
        save(PLAN, receipt)
        return
    require(action == "run" and receipt == json.loads(PLAN.read_text()), "Drift")
    WORK.mkdir(exist_ok=True)
    require(not (WORK / "seal.json").exists(), "Already sealed")
    marker = WORK / "plan"
    if not marker.exists():
        with marker.open("x") as stream:
            stream.write(digest(PLAN))
    require(marker.read_text() == digest(PLAN), "Earlier plan")
    setup = time.monotonic() - start
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        hashes = dict(pool.map(worker, grid.items()))
    require(receipt == pin()[1], "Final drift")
    save(WORK / "seal.json", {"plan": digest(PLAN), "hashes": hashes, "setup": setup})


if __name__ == "__main__":
    main(sys.argv[1])
