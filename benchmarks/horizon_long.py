"""Check whether giving fixed forecasts the same input length changes the ranking."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

import horizon_score
import horizon_trial as trial
import mobility
from check import HERE, digest, require
from isolation_probe import connect
from paired import paired

PLAN = HERE / "horizon-long-plan.json"
FILE = trial.ROOT / "long.json"
SEAL = trial.ROOT / "long-seal.json"
TIMES = range(144, 312, 3)


def pin():
    grid, receipt = trial.pin()
    require(receipt == json.loads(trial.PLAN.read_text()), "Base plan")
    return grid, {
        "plan": digest(trial.PLAN),
        "adapter": digest(Path(__file__)),
        "control": "All quarterly test origins and requests in the base plan. Use 144 monthly observations also for rolling and phase, all other inputs and limits unchanged. Check same historical vintage. Pair MAE by year and report coverage and width on all three leads. Separate diagnostic with no new population or promotion.",
    }


async def generate(name, seq, home):
    private = [home, str(trial.ROOT), "same_history_marker_002"]
    (Path(home) / private[-1]).write_text(private[-1])
    start = time.monotonic()
    rows = []
    with patch.multiple(mobility, WEEK=12, LIMITS=trial.POLICY):
        async with connect({}, private) as client:
            info = await client.tool("capabilities")
            require(
                all(
                    set(trial.MODES) <= set(info["contracts"][c]["forecast_mode"])
                    for c in mobility.CAPS
                ),
                "Discovery",
            )
            for j, t in enumerate(TIMES):
                arms = {}
                for k in trial.MODES[:2][:: 1 if j % 2 == 0 else -1]:
                    inputs = {
                        "values": seq[t - 144 : t],
                        "forecast_mode": k,
                        "period": 12,
                        "horizon": 3,
                        "capacity": max(seq[:72]),
                    }
                    arms[k] = await mobility.measure(
                        client, inputs, t in (144, 309), private
                    )
                rows.append(
                    {"t": t, "results": arms, "elapsed": time.monotonic() - start}
                )
                if j % 10 == 0:
                    print(name, j, flush=True)
                start = time.monotonic()
    return rows


def score(grid):
    start = time.monotonic()
    seal = json.loads(SEAL.read_text())
    require(seal == {"data": digest(FILE), "plan": digest(PLAN)}, "Long seal")
    base = horizon_score.score()
    raw = json.loads(FILE.read_text())
    require(set(raw) == set(grid), "Sources")
    stats = {}
    maximum = 0
    for name, seq in grid.items():
        path = trial.ROOT / f"{name}-predictions.json"
        records, _ = horizon_score.replay(seq, json.loads(path.read_text()))
        require([r["t"] for r in raw[name]] == list(TIMES), "Origins")
        stats[name] = {}
        for mode in trial.MODES[:2]:
            errors = []
            pairs = []
            comparisons = []
            times = []
            for row, ref in zip(raw[name], records, strict=True):
                require(
                    0 < row["elapsed"] <= 300
                    and set(row["results"]) == set(trial.MODES[:2]),
                    "Case",
                )
                maximum = max(
                    maximum, row["elapsed"] + base["results"][name]["slowest_case"]
                )
                r = row["results"][mode]
                require(
                    r["parity"] == [True] * (3 if row["t"] in (144, 309) else 2)
                    and 0 < r["seconds"] <= 60
                    and 0 < r["peak"] <= 1024**2,
                    "Parity",
                )
                times.append(r["seconds"])
                mae = fmean(
                    abs(x - y) for x, y in zip(r["point"], ref["actual"], strict=True)
                )
                errors.append(mae)
                pairs.append(list(zip(ref["actual"], r["band"], strict=True)))
                comparisons.append((ref["year"], ref["mae"]["prequential"], mae))
            stats[name][mode] = {
                "seconds": sum(times),
                "mae": fmean(errors),
                "mae_saved_by_policy": paired(comparisons),
                "band": horizon_score.band_score([v for q in pairs for v in q]),
                "by_lead": [
                    horizon_score.band_score([q[i] for q in pairs]) for i in range(3)
                ],
            }
    require(maximum + time.monotonic() - start < 300, "Combined budget")
    return {"seal": seal, "base": digest(trial.ROOT / "seal.json"), "results": stats}


def main(action):
    grid, receipt = pin()
    if action == "pin":
        trial.save(PLAN, receipt)
        return
    require(receipt == json.loads(PLAN.read_text()), "Plan")
    if action == "score":
        print(json.dumps(score(grid), indent=2, sort_keys=True, allow_nan=False))
        return
    require(action == "run", "Action")
    data = {}
    for name, seq in grid.items():
        with (
            tempfile.TemporaryDirectory(dir=trial.ROOT) as home,
            patch.dict(os.environ, XDG_RUNTIME_DIR=home, MODEL_POOL_HOME=home),
        ):
            data[name] = asyncio.run(generate(name, seq, home))
    require(receipt == pin()[1], "Final drift")
    trial.save(FILE, data)
    trial.save(SEAL, {"data": digest(FILE), "plan": digest(PLAN)})


if __name__ == "__main__":
    main(sys.argv[1])
