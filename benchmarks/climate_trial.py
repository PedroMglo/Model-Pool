"""Cross-domain replication using the same two-step forecast requests as in Portugal."""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import duo_trial as base
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save

ROOT = base.ROOT.parent / "climate"
WORK = ROOT / "predictions"
PLAN = HERE / "climate-plan.json"
SOURCE = "https://www.ncei.noaa.gov/pub/data/cirs/climdiv/"
README = "b77187cdddfa6ef87c5a5c8eeee2321cbda85e03c0aa6318e547c05236428416"
SOURCES = {
    "rain": {
        "file": "climdiv-pcpnst-v1.0.0-20261207",
        "unit": "inch",
        "element": "01",
        "sha256": "5582e0217f1895a82b77768544262f1ec55742ddd40b87da7bf3bf20cf0ab608",
    },
    "temperature": {
        "file": "climdiv-tmpcst-v1.0.0-20261207",
        "unit": "degF",
        "element": "02",
        "sha256": "62b2209aefdc21b555bb40f4e51ae27147432099b330fb3493fe378f13d37ed5",
    },
}
REGIONS = range(101, 110)
WORKERS = 4


def extract(lines, element):
    require(element in ("01", "02"), "Element")
    ranges = (0, 99.99) if element == "01" else (-50, 140)
    years = {}
    for line in lines:
        region = int(line[:3])
        year = int(line[6:10])
        if region not in REGIONS or not 2000 <= year <= 2025:
            continue
        require(
            line[3:6] == "0" + element
            and len(line) >= 94
            and not line[94:].strip()
            and (region, year) not in years,
            "Record",
        )
        monthly = [float(line[i : i + 7]) for i in range(10, 94, 7)]
        require(all(ranges[0] <= x <= ranges[1] for x in monthly), "Missing or invalid")
        years[region, year] = monthly
    require(len(years) == 26 * len(REGIONS), "Year coverage")
    return {
        r: [x for year in range(2000, 2026) for x in years[r, year]] for r in REGIONS
    }


def pin():
    verify()
    require(
        os.getenv("MODEL_POOL_CONSUMER") == "regional-series"
        and digest(ROOT / "state-readme.txt") == README,
        "Design",
    )
    grid = {}
    for name, spec in SOURCES.items():
        path = ROOT / name
        require(digest(path) == spec["sha256"], "File")
        for code, series in extract(
            path.read_text().splitlines(), spec["element"]
        ).items():
            grid[f"{name}-{code}"] = (12, series)
    helpers = json.loads(base.PLAN.read_text())["helpers"].keys()
    machine = base.seal(
        [
            next(
                s
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
            sorted(os.sched_getaffinity(0)),
            Path("/proc/meminfo").read_text().splitlines()[0],
        ]
    )
    return grid, {
        "lock": LOCK,
        "engine": base.fingerprint(),
        "consumer": "regional-series",
        "network": network(),
        "credit": "NOAA National Centers for Environmental Information, nClimDiv, 20261207. Regional selection and forecasts by Model Pool. US public domain per NCEI Open Data Policy section on federal information.",
        "source": SOURCE,
        "sources": SOURCES,
        "dictionary": README,
        "machine": machine,
        "helpers": {
            k: digest(HERE / k)
            for k in (*helpers, "climate_trial.py", "climate_score.py")
        },
        "regions": list(REGIONS),
        "partition": base.seal(grid),
        "modes": base.MODES,
        "policy": base.POLICY,
        "workers": WORKERS,
        "case_seconds": 300,
        "prompts": base.mobility.PROMPTS,
        "population": "All nine US climate regions, both series, all months Jan 2000 through Dec 2025, one published vintage, no imputation. These are correlated regions, one new agency. Do not mix units.",
        "cases": "2018 through 2025 in 16 disjoint semesters. Previous 216 months only. Same origins, methods, calibration, order and controls as duo. Capacity at maximum of first 216 values only for dependency validation. No retries. Seal before scoring.",
        "comparison": "Primary MAE seasonal_pair versus seasonal_single. Also rolling, phase, prequential, four fixed rules, each omission, development-best fixed single and pair by 12 windows immediately preceding evaluation, and trailing 18-year median for each calendar month. Equal region weights per variable. Count per-region wins and times. Descriptive 95% resampling by year and by region separately, 2000 draws. No promotion.",
        "criteria": "Require positive lower bounds on savings by year AND region against dynamic single, rolling, best initial single and calendar median separately for BOTH variables. No credit for ties. Report band coverage, cost and failures.",
    }


def worker(item):
    with patch.multiple(base, ROOT=ROOT, WORK=WORK):
        return base.worker(item)


def main(action):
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
