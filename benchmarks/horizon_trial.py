"""Portuguese monthly forecasts, pinned separately from the v1 populations."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import mobility
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/horizon"
PLAN = HERE / "horizon-plan.json"
SOURCES = {
    "tour": {
        "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/tour_occ_nim?lang=en&geo=PT&c_resid=TOTAL&unit=NR&nace_r2=I551-I553",
        "sha256": "75652d74ae4bf902962cb64d36cef145a57d5909a30dea0c0a6a1a2487df8a1a",
        "dimensions": {
            "freq": "M",
            "geo": "PT",
            "unit": "NR",
            "c_resid": "TOTAL",
            "nace_r2": "I551-I553",
        },
    },
    "industry": {
        "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/sts_inpr_m?lang=en&geo=PT&unit=I21&s_adj=NSA&indic_bt=PRD&nace_r2=C",
        "sha256": "9a05614fd551523563c21ae61792dd83bf5e7cb3bf92e075db7f83c5c547e60b",
        "dimensions": {
            "freq": "M",
            "geo": "PT",
            "unit": "I21",
            "indic_bt": "PRD",
            "nace_r2": "C",
            "s_adj": "NSA",
        },
    },
}
MODES = ["rolling", "phase", "prequential"]
POLICY = {**mobility.LIMITS, "max_mib": 1024}
STARTS = range(72, 312, 3)


def series(data, dimensions):
    axes = data["dimension"]
    require(
        data["id"][-1] == "time"
        and set(axes) == set(dimensions) | {"time"}
        and all(axes[k]["category"]["index"] == {v: 0} for k, v in dimensions.items()),
        "Dimension",
    )
    grid = axes["time"]["category"]["index"]
    months = [
        f"{year}-{month:02d}" for year in range(2000, 2026) for month in range(1, 13)
    ]
    indices = [grid.get(m) for m in months]
    require(
        None not in indices and indices == list(range(indices[0], indices[0] + 312)),
        "Monthly grid",
    )
    seq = [data["value"].get(str(i)) for i in indices]
    require(
        all(
            type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 1e9 for v in seq
        ),
        "Observation",
    )
    return seq


def pin():
    network()
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "horizon-pt", "Consumer")
    grid = {}
    for name, spec in SOURCES.items():
        path = ROOT / f"{name}.json"
        require(digest(path) == spec["sha256"], "Source")
        grid[name] = series(json.loads(path.read_text()), spec["dimensions"])
    return grid, {
        "lock": LOCK,
        "engine": fingerprint(),
        "consumer": "horizon-pt",
        "sources": SOURCES,
        "credit": "Eurostat, tour_occ_nim and sts_inpr_m. Retrieved 2026-12-19. Subset and analysis by Model Pool. https://ec.europa.eu/eurostat/help/copyright-notice",
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "horizon_trial.py",
                "horizon_score.py",
                "check.py",
                "mobility.py",
                "isolation_probe.py",
                "disconnected_trial.py",
                "olm_review.py",
                "paired.py",
            )
        },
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
        "population": "Supplement only. Portugal Jan 2000 to Dec 2025, published vintage, unadjusted monthly observations. Two series with potential common shocks. No interpolation. 2000-05 initial history, 2006-11 warm-up, score 56 disjoint quarters per series in 2012-25.",
        "decision": "Each candidate receives the latest 72 values. Prequential gets 144 to replay 24 prior quarters. Pick best by 12-quarter MAE, restrict rolling and phase to at least eight strict wins over better of last and seasonal. Ties in order last, seasonal, rolling, phase. Replay all ablations. Quantile rank 11 of 12 previous realized policy errors per lead.",
        "metrics": "MAE per source, paired improvement and descriptive bootstrap by calendar year. Empirical band hits, width, width plus twenty times distance outside, per lead and simultaneous coverage. No pooling units or promotions. Time and peak memory of analyze, including warm-up separately.",
        "requests": {
            "modes": MODES,
            "policy": POLICY,
            "period": 12,
            "horizon": 3,
            "capacity": "max first 72, only to check downstream arithmetic",
            "prompts": mobility.PROMPTS,
            "checks": "Rotate modes per quarter, preview, analyze and both ask every time. CLI and critical refusal at first and last scored origin. No network. 300s per quarter including setup and scoring.",
        },
    }


async def generate(name, seq, home, probe=False):
    private = [str(home), str(ROOT), "horizon_marker_3182"]
    (home / private[-1]).write_text(private[-1])
    start = time.monotonic()
    rows = []
    check = mobility.check_output

    def output(out, inputs):
        row = check(out, inputs)
        row["selection"] = out["result"]["forecast"].get("selection")
        return row

    with patch.multiple(mobility, WEEK=12, LIMITS=POLICY, check_output=output):
        async with connect({}, private) as client:
            info = await client.tool("capabilities")
            require(
                all(
                    set(MODES) <= set(info["contracts"][c]["forecast_mode"])
                    for c in mobility.CAPS
                ),
                "Discovery",
            )
            for j, t in enumerate([144] if probe else STARTS):
                modes = MODES if t >= 144 else MODES[:2]
                offset = j % len(modes)
                batch = {}
                for mode in modes[offset:] + modes[:offset]:
                    size = 144 if mode == "prequential" else 72
                    inputs = {
                        "values": seq[t - size : t],
                        "forecast_mode": mode,
                        "period": 12,
                        "horizon": 3,
                        "capacity": max(seq[:72]),
                    }
                    batch[mode] = await mobility.measure(
                        client, inputs, t in (144, 309), private
                    )
                rows.append(
                    {"t": t, "results": batch, "elapsed": time.monotonic() - start}
                )
                if j % 10 == 0:
                    print(name, j, flush=True)
                start = time.monotonic()
    return rows


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main(action):
    if action == "probe":
        grid = {"probe": [2, 7, 5, 4] * 36}
    else:
        grid, receipt = pin()
        if action == "pin":
            save(PLAN, receipt)
            return
        require(action == "run" and receipt == json.loads(PLAN.read_text()), "Drift")
    hashes = {}
    for name, seq in grid.items():
        with (
            tempfile.TemporaryDirectory(dir=ROOT) as d,
            patch.dict(os.environ, XDG_RUNTIME_DIR=d, MODEL_POOL_HOME=d),
        ):
            rows = asyncio.run(generate(name, seq, Path(d), action == "probe"))
        if action == "probe":
            return
        path = ROOT / f"{name}-predictions.json"
        save(path, rows)
        hashes[name] = digest(path)
    require(receipt == pin()[1], "Final drift")
    save(ROOT / "seal.json", {"plan": digest(PLAN), "hashes": hashes})


if __name__ == "__main__":
    main(sys.argv[1])
