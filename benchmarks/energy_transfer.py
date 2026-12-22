"""Two independent origins. Seal every prediction before computing future excess."""

import asyncio
import csv
import hashlib
import io
import json
import math
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.alerts import RULES
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/Q01/transfer"
WORK = ROOT / "predictions"
PLAN = HERE / "energy-transfer-plan.json"
SOURCES = {
    "tetouan": {
        "id": 849,
        "file": "Tetuan City power consumption.csv",
        "url": "https://archive.ics.uci.edu/static/public/849/power+consumption+of+tetouan+city.zip",
        "doi": "https://doi.org/10.24432/C5B034",
        "credit": "A. Salam and A. El Hibaoui. Power Consumption of Tetouan City. UCI, 2018. CC BY 4.0.",
        "zip": "3c4bf684161180937043a9fb65701a83d44b740b0d42f0492b6e7aec57ddbbfe",
        "csv": "ca8b2f30cf07dd872cb7f2aa45dac110ee38dbe5fc5910a6ff4bcc530dae3a40",
        "rows": 52416,
        "minutes": 10,
        "series": ["zone1", "zone2", "zone3"],
        "conversion": "Six consecutive readings per hour, arithmetic mean per zone in original power units. All zones count as one origin.",
    },
    "steel": {
        "id": 851,
        "file": "Steel_industry_data.csv",
        "url": "https://archive.ics.uci.edu/static/public/851/steel+industry+energy+consumption.zip",
        "doi": "https://doi.org/10.24432/C52G8C",
        "credit": "Sathishkumar V E, C. Shin and Y. Cho. Steel Industry Energy Consumption. UCI, 2021. CC BY 4.0.",
        "zip": "d82d28b33780ff1582507fcf08ae764ff648af459d58234370c551e62aadeaef",
        "csv": "9b1cee6f9cb9cd9df2b95814ca90a9a2ff15b7f5f1fba0fae3c643e82072eacc",
        "rows": 35040,
        "minutes": 15,
        "series": ["steel"],
        "conversion": "Sum four consecutive Usage_kWh values per hour. Treat midnight at end of each group of 96 records as the last interval of that reporting day. Verify date, time and NSM before use.",
    },
}
CAPS = ["forecast", "capacity_plan"]
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 1024, "max_steps": 2}
MODES = ["capacity_alert", "capacity_cost"]
PRICES = [5, 1, 20]
COSTS = [{"miss": m, "false_alarm": 1} for m in PRICES]
PROMPTS = ["Previsão e folga de capacidade", "Forecast and headroom"]
WARMUP = 840
STEP = 6
PERIOD = 24
LIMIT = 300


def load():
    grid = {}
    for source, spec in SOURCES.items():
        path = ROOT / f"{spec['id']}.zip"
        require(digest(path) == spec["zip"], "Source archive")
        with ZipFile(path) as archive:
            require(
                archive.namelist() == [spec["file"]]
                and archive.getinfo(spec["file"]).file_size <= 5000000,
                "Payload",
            )
            raw = archive.read(spec["file"])
        require(hashlib.sha256(raw).hexdigest() == spec["csv"], "CSV digest")
        rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
        head = next(rows)
        urban = source == "tetouan"
        slots = 60 // spec["minutes"]
        columns = [6, 7, 8] if urban else [1]
        require(
            [" ".join(head[j].split()) for j in columns]
            == (
                [f"Zone {k} Power Consumption" for k in (1, 2, 3)]
                if urban
                else ["Usage_kWh"]
            ),
            "Series identity",
        )
        values = {k: [] for k in spec["series"]}
        for i, row in enumerate(rows):
            if urban:
                expected = datetime(2017, 1, 1) + timedelta(minutes=i * 10)
                require(
                    datetime.strptime(row[0], "%m/%d/%Y %H:%M") == expected, "City grid"
                )
            else:
                second = ((i + 1) % 96) * 900
                expected = datetime(2018, 1, 1) + timedelta(
                    days=i // 96, seconds=second
                )
                require(
                    datetime.strptime(row[0], "%d/%m/%Y %H:%M") == expected
                    and int(row[7]) == second,
                    "Steel grid",
                )
            for name, j in zip(spec["series"], columns, strict=True):
                value = float(row[j])
                require(math.isfinite(value) and 0 <= value <= 1e9, "Energy")
                values[name].append(value)
        for name, seq in values.items():
            require(
                len(seq) == spec["rows"] and len(seq) % slots == 0, "Incomplete grid"
            )
            grid[name] = [
                math.fsum(seq[i : i + slots]) / (slots if urban else 1)
                for i in range(0, len(seq), slots)
            ]
    return grid


def starts(series):
    return range(WARMUP, len(series) - STEP + 1, STEP)


def threshold(seq):
    return sorted(seq[:WARMUP])[math.ceil(0.95 * WARMUP) - 1]


def pin():
    network()
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "energy-transfer", "Consumer")
    grid = load()
    return grid, {
        "lock": LOCK,
        "engine": fingerprint(),
        "sources": SOURCES,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "energy_transfer.py",
                "energy_score.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "olm_review.py",
                "paired.py",
            )
        },
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "population": {
            k: {
                "hours": len(v),
                "cases": len(starts(v)),
                "tail": (len(v) - WARMUP) % STEP,
                "partition": seal(list(starts(v))),
            }
            for k, v in grid.items()
        },
        "history": WARMUP,
        "step": STEP,
        "period": PERIOD,
        "policy": POLICY,
        "case_seconds": LIMIT,
        "clients": 4,
        "modes": MODES,
        "costs": COSTS,
        "rules": list(RULES),
        "prompts": PROMPTS,
        "scope": "Supplement to Q01, two new sources. All complete six-hour windows after first 35 days. No future, calendar, load labels or exogenous variables. Fixed 95th order quantile on initial hourly observations by series. No tuning. A strict excess at any future step is one event.",
        "comparison": "Primary cost FP + 5 FN per horizon. Same input and budget. Alternate the order of the current selector and the new horizon alert. Sensitivity to miss prices 1 and 20 in same new call. Compare each issued rule, silence and constant alert. Replay leave-one-rule-out selection from historical losses only. Report policy controls as joint analysis, no latency credit for shared outputs. Count newly correct, lost and common errors. Unit of replication is source.",
        "audit": "Preview and analyze every request over isolated stdio. One client per series. First window and every 112th thereafter via PT and EN ask and CLI too. Test critical refusal in audits. Verify reconstruction, dependencies, proponent count, peaks, step and resource limits. Seal predictions before outcome comparison. Total deadline includes setup and scoring. No failed case may be silently dropped.",
    }


def extract(out, inputs):
    run = out["execution"]
    require(
        run["models_loaded"] == run["generative_calls"] == 0
        and run["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Resources",
    )
    if out["status"] != "ok":
        require(not out.get("result"), "Unexpected partial")
        return {"error": out["error"]["code"]}
    res = out["result"]
    first, last = out["evidence"]
    require(
        run["steps"] == CAPS
        and run["steps_used"] == 2
        and first["id"] in out["result_evidence"]["forecast"]
        and first["id"] in last["depends_on"]
        and last["id"] in out["result_evidence"]["capacity_plan"],
        "Trace",
    )
    f = res["forecast"]
    plan = res["capacity_plan"]
    d = f["alert_selection"]
    cap = inputs["capacity"]
    point = f["forecast"]
    require(
        len(point) == STEP
        and d
        == plan["alert_selection"]
        == out["operations"][0]["provenance"]["alert_selection"]
        and d["origins"] == first["location"]["validation_origins"]
        and d["capacity"] == cap
        and d["costs"] == COSTS[0]
        and plan["headroom"] == [cap - v for v in point]
        and plan["exceeded_steps"] == [i for i, v in enumerate(point, 1) if v > cap],
        "Accounting",
    )
    if inputs["forecast_mode"] == "capacity_cost":
        return {"point": point, "selected": d["selected"], "alert": max(point) > cap}
    require(
        d["origins"] == list(range(7 * PERIOD, WARMUP, STEP))
        and d["observed_excesses"]
        == sum(max(inputs["values"][t : t + STEP]) > cap for t in d["origins"]),
        "Disjoint origins",
    )
    decisions = {}
    for v, cost in zip([d, *d["scenarios"]], COSTS, strict=True):
        scores = v["candidates"]
        require(
            set(scores) == set(RULES)
            and v["costs"] == cost
            and scores["point"]["alert"] == (max(point) > cap)
            and scores["band"]["alert"] == bool(plan["possible_excess_steps"]),
            "Signals",
        )
        for rule, r in scores.items():
            yes, n = d["votes"][rule]
            require(
                r["alert"] == (yes * cost["miss"] > n - yes)
                and r["loss"] == r["false_alarms"] + cost["miss"] * r["misses"],
                "Rule",
            )
        selected = min(RULES, key=lambda k: scores[k]["loss"])
        require(
            selected == v["selected"] and v["alert"] == scores[selected]["alert"],
            "Selector",
        )
        decisions[str(cost["miss"])] = {
            "selected": selected,
            "alert": v["alert"],
            "flags": {k: scores[k]["alert"] for k in RULES},
            "loss": {k: scores[k]["loss"] for k in RULES},
        }
    return {"point": point, "decisions": decisions}


async def measure(client, mode, values, cap, audit, private):
    inputs = {
        "values": values,
        "period": PERIOD,
        "horizon": STEP,
        "capacity": cap,
        "forecast_mode": mode,
        "alert_costs": COSTS[0],
    }
    if mode == "capacity_alert":
        inputs["alert_scenarios"] = COSTS[1:]
    args = {"inputs": inputs, "policy": POLICY}
    req = {"capabilities": CAPS, **args}
    plan = await client.tool("preview", request=req)
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"]["forecast_mode"] == mode
        and plan["planning"]["alert_selection"]["costs"] == COSTS[0],
        "Preview",
    )
    if audit:
        deny = await client.tool(
            "analyze", request={**req, "policy": {**POLICY, "risk": "critical"}}
        )
        require(
            deny["status"] == "abstain"
            and not deny.get("result")
            and not deny["execution"]["steps"],
            "Critical refusal",
        )
    start = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - start
    row = extract(out, inputs)
    if audit:
        checks = [
            await client.tool("ask", instruction=q, presentation="diagnostic", **args)
            for q in PROMPTS
        ]
        checks.append(await asyncio.to_thread(cli, req))
        require(all(k not in json.dumps(checks) for k in private), "CLI disclosure")
        parity = [
            row == extract(other, inputs) and "error" not in row for other in checks
        ]
        row["parity"] = parity
    row.update(seconds=elapsed, peak=out["execution"]["peak_tree_rss_kib"])
    return row


async def generate(name, seq, home, probe=False):
    started = time.monotonic()
    network()
    private = [str(home), str(ROOT), "energy_marker_aa380"]
    (home / private[-1]).write_text(private[-1])
    cap = threshold(seq)
    launch = asyncio.create_subprocess_exec
    files = {}
    with (home / "err").open("xb") as log:

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=log, **kwargs)

        with patch.object(asyncio, "create_subprocess_exec", logged):
            async with connect({}, private) as client:
                caps = await client.tool("capabilities")
                require(
                    all(
                        set(MODES) <= set(caps["contracts"][c]["forecast_mode"])
                        for c in CAPS
                    ),
                    "Discovery",
                )
                overhead = time.monotonic() - started
                for j, t in enumerate(starts(seq)):
                    start = time.monotonic()
                    rows = {}
                    for mode in MODES if j % 2 == 0 else MODES[::-1]:
                        rows[mode] = await measure(
                            client,
                            mode,
                            seq[t - WARMUP : t],
                            cap,
                            j % 112 == 0,
                            private,
                        )
                    if probe:
                        return {
                            k: (r.get("error"), r["parity"]) for k, r in rows.items()
                        }
                    case = WORK / f"{name}-{j}.json"
                    with case.open("x") as stream:
                        json.dump(
                            {"elapsed": time.monotonic() - start, "rows": rows},
                            stream,
                            allow_nan=False,
                        )
                    files[case.name] = digest(case)
                    if j % 112 == 0:
                        print(
                            name, j + 1, len(starts(seq)), file=sys.stderr, flush=True
                        )
    require(all(k not in (home / "err").read_text() for k in private), "Log disclosure")
    return files, overhead


def worker(args):
    with (
        tempfile.TemporaryDirectory() as d,
        patch.dict(os.environ, XDG_RUNTIME_DIR=d, MODEL_POOL_HOME=d),
    ):
        return asyncio.run(generate(*args, Path(d)))


def run():
    start = time.monotonic()
    grid, receipt = pin()
    require(receipt == json.loads(PLAN.read_text()), "Drift")
    WORK.mkdir()
    setup = time.monotonic() - start
    with ProcessPoolExecutor(max_workers=4) as pool:
        shards = list(pool.map(worker, grid.items()))
    require(pin()[1] == receipt, "Final drift")
    with (WORK / "seal").open("x") as stream:
        json.dump(
            {
                "plan": digest(PLAN),
                "hashes": {k: v for files, _ in shards for k, v in files.items()},
                "setup": setup + max(seconds for _, seconds in shards),
            },
            stream,
            sort_keys=True,
        )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.dict(os.environ, XDG_RUNTIME_DIR=folder, MODEL_POOL_HOME=folder),
    ):
        action = sys.argv[1]
        if action == "probe":
            print(
                asyncio.run(
                    generate(
                        "probe",
                        [(i * 53) % 83 for i in range(WARMUP + STEP)],
                        Path(folder),
                        True,
                    )
                )
            )
        elif action == "plan":
            print(json.dumps(pin()[1], indent=2, allow_nan=False))
        elif action == "run":
            run()
        else:
            raise ValueError("Action")
