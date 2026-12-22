"""Prospective test of cost-sensitive seasonal forecasts on a new energy source."""

import asyncio
import csv
import hashlib
import io
import json
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import household
import numpy as np
from check import HERE, LOCK, call, digest, require, server, verify
from household import CAPS, POLICY, PROMPTS, ROOT
from household_score import summary
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.seasonal import MEMBERS, phase_batch

SOURCE = ROOT / "appliances.zip"
SHA = "2fccf354445d886e7917620b0195db1f3e3e34d5a067a93b844694a4c561255a"
TEXT = "2820bf712ad0275cb18b85a05250926100d8e65ebb9f4d2d016ca91ea152a25d"
PLAN = HERE / "appliances-plan.json"
WORK = ROOT / "appliances"
COSTS = {f"cost_{w}": {"false_alarm": 1, "miss": w} for w in (1, 5, 20)}
MODES = [*household.MODES, *COSTS]
CASES = list(range(28 * 48, 19735 // 3 - 11, 12))
LIMIT = 300


def pin():
    verify()
    require(digest(SOURCE) == SHA, "ZIP")
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "household.py", "household_score.py", "olm_review.py")
        },
        "doi": "https://doi.org/10.24432/C5VC8G",
        "credit": "Candanedo, 2017, UCI, CC BY 4.0",
        "sha256": SHA,
        "text": TEXT,
        "partition": seal(CASES),
        "n": len(CASES),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "modes": MODES,
        "costs": COSTS,
        "scope": "Appliances only, all 19735 ten-minute records in source order. Sum three Wh values per half-hour, multiply by 2/1000 to obtain mean kW. Calibrate once on first 28 days, nearest-rank p95. Use every complete following non-overlapping six hours, previous seven days only. One remaining ten-minute record and two complete half-hours do not form another case.",
        "method": "Rotate seven modes including prior four controls. All previews and analyze, PT and EN ask and CLI every 40 origins starting at zero. Also five individual phase components and four omissions. Primary cost FP + w * FN at each prespecified w. F1, peak MAE and band coverage descriptive. One origin source, no tuning, one deadline per case incl shared setup.",
    }


def load():
    with ZipFile(SOURCE) as archive:
        raw = archive.read("energydata_complete.csv")
    require(hashlib.sha256(raw).hexdigest() == TEXT, "CSV")
    start = datetime(2016, 1, 11, 17)
    rows = csv.DictReader(io.StringIO(raw.decode()))
    values = []
    for i, r in enumerate(rows):
        require(
            datetime.fromisoformat(r["date"]) == start + timedelta(minutes=10 * i),
            "Grid",
        )
        values.append(int(r["Appliances"]))
    require(len(values) == 19735 and min(values) >= 0, "Energy")
    grid = np.array(values[:-1]).reshape(-1, 3).sum(axis=1) * 2 / 1000
    return grid, float(np.quantile(grid[: CASES[0]], 0.95, method="inverted_cdf"))


def extract(out, cap, costs):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["steps"] == CAPS
        and ex["steps_used"] == 2
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["peak_tree_rss_kib"] <= 1024**2
        and all(out["result_evidence"][c] for c in CAPS),
        "Execution",
    )
    projection, plan = (out["result"][c] for c in CAPS)
    point = projection["forecast"]
    bands = projection["empirical_band"]
    require(
        len(point) == len(bands) == 12
        and plan["capacity"] == cap
        and plan["exceeded_steps"] == [i + 1 for i, v in enumerate(point) if v > cap]
        and plan["possible_excess_steps"]
        == [i + 1 for i, b in enumerate(bands) if b[1] > cap],
        "Threshold",
    )
    selection = projection.get("alert_selection")
    if costs:
        require(
            selection == plan["alert_selection"]
            and selection["costs"] == costs
            and selection["origins"] == [288, 240, 192, 144]
            and selection["selected"] == projection["method"],
            "Selection",
        )
    else:
        require(selection is None, "Control")
    return {
        "point": point,
        "band": bands,
        "alarm": bool(plan["exceeded_steps"]),
        "method": projection["method"],
    }


async def measure(client, index, history, cap):
    rows = {}
    offset = index % len(MODES)
    for name in MODES[offset:] + MODES[:offset]:
        costs = COSTS.get(name)
        mode = "capacity_cost" if costs else name
        inputs = {
            "values": history.tolist(),
            "period": 48,
            "horizon": 12,
            "capacity": cap,
            "forecast_mode": mode,
        }
        if costs:
            inputs["alert_costs"] = costs
        args = {"inputs": inputs, "policy": POLICY}
        req = {"capabilities": CAPS, **args}
        plan = await call(client, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["forecast_mode"] == mode
            and plan["planning"].get("alert_selection", {}).get("costs") == costs,
            "Plan",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        row = extract(out, cap, costs)
        checks = []
        if index % 40 == 0:
            for q in PROMPTS:
                other = await call(
                    client, "ask", dict(args, instruction=q, presentation="diagnostic")
                )
                checks.append(extract(other, cap, costs) == row)
            checks.append(extract(await asyncio.to_thread(cli, req), cap, costs) == row)
        rows[name] = dict(
            row,
            seconds=elapsed,
            peak=out["execution"]["peak_tree_rss_kib"],
            parity=checks,
        )
    for name in (*MEMBERS, "analog", *("without_" + m for m in MEMBERS)):
        peak = name == "analog"
        family = ("level_transfer", "analog") if peak else MEMBERS
        omit = (
            [name[8:]]
            if name.startswith("without_")
            else [k for k in family if k != name]
        )
        start = time.monotonic()
        point = phase_batch(history[None, :], 48, 12, omit=omit, peak=peak)["forecast"][
            0
        ].tolist()
        rows[name] = {
            "point": point,
            "alarm": max(point) > cap,
            "seconds": time.monotonic() - start,
        }
    for name in COSTS:
        require(
            rows[name]["point"] == rows[rows[name]["method"]]["point"],
            "Candidate identity",
        )
    return rows


async def predict():
    start = time.monotonic()
    receipt = pin()
    require(receipt == json.loads(PLAN.read_text()), "Plan changed")
    grid, cap = load()
    WORK.mkdir()
    hashes = {}
    async with server() as (client, _):
        caps = await call(client, "capabilities", {})
        require("alert_costs" in caps["contracts"]["capacity_plan"], "Discovery")
        setup = time.monotonic() - start
        for j, i in enumerate(CASES):
            tick = time.monotonic()
            rows = await measure(client, j, grid[i - 336 : i], cap)
            elapsed = setup + time.monotonic() - tick
            require(elapsed < LIMIT, "Deadline")
            path = WORK / f"{i}.json"
            with path.open("x") as f:
                json.dump({"elapsed": elapsed, "rows": rows}, f, allow_nan=False)
            hashes[path.name] = digest(path)
            if j % 40 == 0:
                print(j + 1, file=sys.stderr, flush=True)
    require(pin() == receipt, "Drift")
    with (WORK / "sealed.json").open("x") as f:
        json.dump(
            {"plan": digest(PLAN), "hashes": hashes, "setup": setup}, f, sort_keys=True
        )


def score():
    path = WORK / "sealed.json"
    manifest = json.loads(path.read_text())
    hashes = manifest["hashes"]
    receipt = pin()
    require(
        manifest["plan"] == digest(PLAN)
        and receipt == json.loads(PLAN.read_text())
        and set(hashes) == {f"{i}.json" for i in CASES}
        and all(digest(WORK / k) == v for k, v in hashes.items()),
        "Seal",
    )
    grid, cap = load()
    records = [
        (cap, grid[i : i + 12], json.loads((WORK / f"{i}.json").read_text()))
        for i in CASES
    ]
    with patch.object(household, "MODES", MODES):
        pooled = summary(records)
    for row in pooled["methods"].values():
        if row["lead_minutes"] is not None:
            row["lead_minutes"] *= 2
    choices = {
        k: dict(Counter(r["rows"][k]["method"] for _, _, r in records)) for k in COSTS
    }
    return {
        "receipt": receipt,
        "setup": manifest["setup"],
        "sealed": digest(path),
        "choices": choices,
        "pooled": pooled,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["predict"]:
        asyncio.run(predict())
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(), indent=2, allow_nan=False))
    elif sys.argv[1:] == ["plan"]:
        print(json.dumps(pin(), indent=2, sort_keys=True))
    else:
        raise SystemExit("plan, predict or score")
