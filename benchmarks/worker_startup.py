"""Recheck sealed outputs and alternate old/new MCPs on the same six origins."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from statistics import median
from unittest.mock import patch

import duo_score
import duo_trial as trial
import mobility
from check import digest, require
from isolation_probe import connect

from model_pool_mcp.qualification import seal
from model_pool_mcp.statistics import forecast

ROOT = trial.ROOT.parent / "lean"
ORDER = ("duo", "lean", "lean", "duo")
MODES = trial.MODES
TOTAL = 800


def inputs(p, seq, t, mode):
    return {
        "period": p,
        "horizon": p // 2,
        "values": seq[t - 18 * p : t],
        "forecast_mode": mode,
        "capacity": max(seq[: 18 * p]),
    }


def compare_all(grid):
    report = json.loads(duo_score.RESULT.read_text())
    require(report["receipt"]["plan"] == digest(trial.PLAN), "Plan")
    proofs = []
    for name in sorted(grid):
        p, seq = grid[name]
        path = trial.WORK / (name + ".json")
        require(digest(path) == report["receipt"]["hashes"][name], "Seal")
        rows = json.loads(path.read_text())
        require(
            duo_score.evaluate(seq, p, rows) == report["results"][name], "Evaluation"
        )
        for r in rows:
            for k in MODES:
                original = r["results"][k]
                new = forecast(inputs(p, seq, r["t"], k))
                require(
                    new["forecast"] == original["point"]
                    and new["empirical_band"] == original["band"]
                    and new["method"] == original["method"],
                    "Forecast drift",
                )
                if "selection" in original:
                    require(
                        new["selection"] == original["selection"], "Selection drift"
                    )
                proofs.append(seal(new))
    require(len(proofs) == TOTAL, "Population")
    return seal(proofs)


async def exercise(grid, home, reverse):
    private = [home, str(trial.ROOT), str(ROOT)]
    cases = []
    for source, spec in trial.SOURCES.items():
        name = source + "-" + spec["primary"]
        p, seq = grid[name]
        for j in (0, 15):
            t = 18 * p + j * p // 2
            for mode in MODES:
                cases.append((name, j, mode, inputs(p, seq, t, mode)))
    rows = []
    async with connect({}, private) as client:
        for name, j, mode, data in reversed(cases) if reverse else cases:
            req = {
                "capabilities": mobility.CAPS,
                "policy": trial.POLICY,
                "inputs": data,
            }
            plan = await client.tool("preview", request=req)
            require(
                plan["status"] == "preview"
                and plan["planning"]["forecast_mode"] == mode
                and not plan["execution"]["steps"],
                "Plan",
            )
            start = time.monotonic()
            out = await client.tool("analyze", request=req)
            elapsed = time.monotonic() - start
            with patch.multiple(mobility, WEEK=data["period"], LIMITS=trial.POLICY):
                mobility.check_output(out, data)
            require(0 < elapsed <= trial.POLICY["max_seconds"], "Deadline")
            rows.append(
                {
                    "name": name,
                    "j": j,
                    "mode": mode,
                    "ms": 1000 * elapsed,
                    "peak_kib": out["execution"]["peak_tree_rss_kib"],
                    "result": seal(out["result"]),
                }
            )
    return rows[::-1] if reverse else rows


def run(i):
    grid, receipt = trial.pin()
    baseline = json.loads(trial.PLAN.read_text())
    require(
        receipt == {**baseline, "engine": receipt["engine"]}
        and (receipt["engine"] == baseline["engine"]) == (ORDER[i] == "duo"),
        "Wrong build",
    )
    result = {
        "engine": receipt["engine"],
        "adapter": digest(Path(__file__)),
        "input": digest(duo_score.RESULT),
    }
    if i < 2:
        result["replay"] = compare_all(grid)
    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
    ):
        result["rows"] = asyncio.run(exercise(grid, folder, i >= 2))
    return result


def summarize(runs):
    require(len(runs) == 4 and all(len(r["rows"]) == 30 for r in runs), "Run count")
    a, b, c, d = runs
    require(
        a["engine"] == d["engine"] != b["engine"] == c["engine"]
        and a["replay"] == b["replay"],
        "Build drift",
    )
    require(
        all(
            r["adapter"] == digest(Path(__file__))
            and r["input"] == digest(duo_score.RESULT)
            for r in runs
        ),
        "Source drift",
    )
    expected = {
        (source + "-" + spec["primary"], j, k)
        for source, spec in trial.SOURCES.items()
        for j in (0, 15)
        for k in MODES
    }
    for group in zip(*(r["rows"] for r in runs), strict=True):
        keys = {(q["name"], q["j"], q["mode"], q["result"]) for q in group}
        require(len(keys) == 1, "MCP result drift")
        key = keys.pop()[:3]
        require(key in expected, "Unexpected case")
        expected.remove(key)
    require(not expected, "Missing cases")
    results = {}
    for mode in MODES:
        results[mode] = {}
        for build in ("duo", "lean"):
            group = [
                q
                for version, r in zip(ORDER, runs, strict=True)
                if version == build
                for q in r["rows"]
                if q["mode"] == mode
            ]
            require(
                len(group) == 12
                and all(
                    0 < q["ms"] <= 60000 and 0 < q["peak_kib"] <= 1024**2 for q in group
                ),
                "Cost",
            )
            results[mode][build] = {
                "median_ms": median(q["ms"] for q in group),
                "peak_kib": max(q["peak_kib"] for q in group),
            }
    return {
        "runs": runs,
        "summary": results,
        "replayed": TOTAL,
        "sequence": list(ORDER),
        "scope": "Component replay of 800 sealed seasonal forecasts. Diagnostic stdio analyze times for first and last origins on three main series. Reverse case order in last two runs. Same machine. No new evaluation cases.",
    }


if __name__ == "__main__":
    if len(sys.argv) == 2:
        print(json.dumps(run(int(sys.argv[1])), allow_nan=False))
    else:
        samples = [
            json.loads((ROOT / f"startup-{i}.json").read_text()) for i in range(4)
        ]
        print(json.dumps(summarize(samples), sort_keys=True, indent=2, allow_nan=False))
