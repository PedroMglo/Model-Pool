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
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/duo"
WORK = ROOT / "predictions"
PLAN = HERE / "duo-plan.json"
SOURCES = {
    "milk": {
        "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/apro_mk_colm?lang=en&geo=PT&unit=THS_T",
        "sha256": "d8f4f7f16f60f9cb4b4c1218138aff08f6fe209fb89f85ab9e3deec997fb41f0",
        "axis": "dairyprod",
        "primary": "D1110D",
        "filters": {"milkitem": "PRD", "freq": "M", "geo": "PT", "unit": "THS_T"},
    },
    "labour": {
        "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m?lang=en&geo=PT&sex=T&unit=THS_PER&s_adj=NSA",
        "sha256": "036eaba1faa83be2feead831ab1df36cf33237f43a7a69600d3007fcced5565e",
        "axis": "age",
        "primary": "TOTAL",
        "filters": {
            "freq": "M",
            "geo": "PT",
            "unit": "THS_PER",
            "sex": "T",
            "s_adj": "NSA",
        },
    },
    "consumption": {
        "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/namq_10_gdp?lang=en&geo=PT&na_item=P31_S14_S15&s_adj=NSA&unit=CLV20_MEUR",
        "sha256": "fdc995a14ff10a0d28688169932e841df2d2fdc6ea702e2987819b94f1b8dba4",
        "axis": "na_item",
        "primary": "P31_S14_S15",
        "filters": {"geo": "PT", "freq": "Q", "s_adj": "NSA", "unit": "CLV20_MEUR"},
    },
}
MODES = ["rolling", "phase", "prequential", "seasonal_single", "seasonal_pair"]
POLICY = {**mobility.LIMITS, "max_mib": 1024}
WORKERS = 3


def extract(data, spec):
    dim = data["dimension"]
    keys = data["id"]
    shape = data["size"]
    axis = spec["axis"]
    require(
        keys[-1] == "time"
        and set(keys) == set(spec["filters"]) | {axis, "time"}
        and len(keys) == len(set(keys)) == len(shape),
        "Dimensions",
    )
    indices = {k: dim[k]["category"]["index"] for k in keys}
    require(
        all(
            sorted(indices[k].values()) == list(range(n))
            for k, n in zip(keys, shape, strict=True)
        ),
        "Codes",
    )
    p = 12 if spec["filters"]["freq"] == "M" else 4
    labels = [
        f"{year}-{i:02d}" if p == 12 else f"{year}-Q{i}"
        for year in range(2000, 2026)
        for i in range(1, p + 1)
    ]
    dates = [indices["time"][label] for label in labels]
    require(dates == list(range(dates[0], dates[0] + 26 * p)), "Calendar")
    series = {}
    inventory = {}
    for code in indices[axis]:
        dims = {**spec["filters"], axis: code}
        offset = 0
        for key in keys[:-1]:
            offset = offset * len(indices[key]) + indices[key][dims[key]]
        cells = [str(offset * shape[-1] + j) for j in dates]
        seq = [data["value"].get(k) for k in cells]
        flags = [data.get("status", {}).get(k) for k in cells]
        missing = sum(x is None for x in seq)
        minor = flags.count("n")
        require(set(flags) <= {None, "p", "n"}, "Unknown quality flag")
        inventory[code] = {
            "missing": missing,
            "negligible": minor,
            "provisional": flags.count("p"),
            "included": not (missing or minor),
        }
        if not (missing or minor):
            require(
                all(
                    type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 1e9
                    for v in seq
                ),
                "Range",
            )
            series[code] = seq
    require(spec["primary"] in series, "Primary missing")
    return p, inventory, series


def pin():
    network()
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "pair-pt", "Consumer")
    grid = {}
    inventory = {}
    for source, spec in SOURCES.items():
        path = ROOT / f"{source}.json"
        require(digest(path) == spec["sha256"], "Source")
        p, inventory[source], seq = extract(json.loads(path.read_text()), spec)
        for k, values in seq.items():
            grid[source + "-" + k] = (p, values)
    return grid, {
        "lock": LOCK,
        "engine": fingerprint(),
        "consumer": "pair-pt",
        "sources": SOURCES,
        "credit": "Eurostat, 19 Dec 2026. Portugal, selected observations and analysis by Model Pool. https://ec.europa.eu/eurostat/help/copyright-notice",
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
        "population": "2000-25 published vintage, including provisional data. Use all code series with complete values and no negligible flags. Three primary series. The rest are correlated secondary tests. No pooling scales, no automatic promotion.",
        "cases": "For each half year from 2018 through 2025 issue the next six months or two quarters given the previous 18 years. Period 12 or 4. Capacity is the highest observation from the initial 18 years, used only for the downstream calculation.",
        "comparison": "Paired MAE of seasonal_pair vs seasonal_single and each other strategy, all four rules and leave-one-out controls. Pair requires lower mean and at least seven strict wins against best individual in twelve earlier disjoint windows. Empirical band rank 11/12 from past calls. Report point coverage per lead, width and whole path, paired descriptive interval by year. Exclude no scored cases.",
        "modes": MODES,
        "policy": POLICY,
        "case_seconds": 300,
        "workers": WORKERS,
        "prompts": mobility.PROMPTS,
        "audit": "Separate stdio store per series, rotate order. Discovery, preview, analyze, ask PT/EN every time. First and last origins also CLI and critical refusal. Cost for analyze only, subject to concurrent load.",
    }


async def generate(name, p, seq, home, probe):
    private = [str(home), str(ROOT), "duo_private_711"]
    (home / private[-1]).write_text(private[-1])
    start = time.monotonic()
    rows = []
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
                    set(MODES) <= set(info["contracts"][c]["forecast_mode"])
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
    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
    ):
        rows = asyncio.run(generate(name, p, seq, Path(folder), False))
    path = WORK / (name + ".json")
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
                    "probe", 4, [i * i % 11 for i in range(72)], Path(folder), True
                )
            )
        return
    start = time.monotonic()
    grid, receipt = pin()
    if action == "pin":
        save(PLAN, receipt)
        return
    require(action == "run" and receipt == json.loads(PLAN.read_text()), "Drift")
    WORK.mkdir()
    setup = time.monotonic() - start
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        hashes = dict(pool.map(worker, grid.items()))
    require(receipt == pin()[1], "Final drift")
    save(WORK / "seal.json", {"plan": digest(PLAN), "hashes": hashes, "setup": setup})


if __name__ == "__main__":
    main(sys.argv[1])
