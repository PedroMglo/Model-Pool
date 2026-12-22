"""Cross-city weekly forecasts and a separate, retrospective interruption test."""

import asyncio
import csv
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/mobility"
PLAN = HERE / "mobility-plan.json"
SOURCES = {
    "capital": {
        "url": "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip",
        "credit": "H. Fanaee-T (2013). Bike Sharing. UCI. CC BY 4.0.",
        "doi": "https://doi.org/10.24432/C5W894",
        "zip": "b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401",
        "member": "day.csv",
        "sha256": "a6bcf826782d3c0fbfdcbeead17cd0884185a0dafe8ff10cd48a874ee7ba18be",
        "days": 731,
        "first": "2011-01-01",
        "rows": 731,
    },
    "seoul": {
        "url": "https://archive.ics.uci.edu/static/public/560/seoul+bike+sharing+demand.zip",
        "credit": "S. Easwaramoorthy (2020). Seoul Bike Sharing Demand. UCI. CC BY 4.0.",
        "doi": "https://doi.org/10.24432/C5F62R",
        "zip": "139e9908f0a3544bb222386855c9ce107e96467306bb8e4ce936aab59e7baac4",
        "member": "SeoulBikeData.csv",
        "sha256": "373339b71a8935d69e9af0abf26a70744632119862eeb3919efb389a7b749c60",
        "days": 365,
        "first": "2017-12-01",
        "rows": 8760,
    },
}
HISTORY = 84
WEEK = 7
MODES = ["rolling", "local", "phase", "phase_peak", "capacity_cost"]
ANOMALIES = ["retrospective", "temporal"]
CAPS = ["forecast", "capacity_plan"]
PROMPTS = ["Previsão e folga de capacidade", "Forecast and headroom"]
DETECT = ["Deteta anomalias", "Detect anomalies"]
LIMITS = {"max_seconds": 60, "max_threads": 1, "max_mib": 2048, "max_steps": 2}
COST = {"false_alarm": 1, "miss": 5}
KEYS = [*SOURCES, "closures"]
LIMIT = 300


def source(city):
    spec = SOURCES[city]
    path = ROOT / f"{city}.zip"
    require(digest(path) == spec["zip"], "Source archive")
    with ZipFile(path) as archive:
        raw = archive.read(spec["member"])
    require(hashlib.sha256(raw).hexdigest() == spec["sha256"], "Member")
    rows = list(csv.DictReader(raw.decode("latin1").splitlines()))
    require(len(rows) == spec["rows"], "Rows")
    return rows


def series(city):
    spec = SOURCES[city]
    rows = source(city)
    first = date.fromisoformat(spec["first"])
    values = []
    for i, r in enumerate(rows):
        if city == "capital":
            require(
                r["dteday"] == (first + timedelta(days=i)).isoformat()
                and int(r["instant"]) == i + 1,
                "Day order",
            )
            n = int(r["cnt"])
            require(n == int(r["casual"]) + int(r["registered"]), "Daily count")
        else:
            require(
                r["Date"] == (first + timedelta(days=i // 24)).strftime("%d/%m/%Y")
                and int(r["Hour"]) == i % 24,
                "Hour order",
            )
            n = int(r["Rented Bike Count"])
        require(n >= 0, "Negative count")
        values.append(n)
    return values


def daily(city):
    seq = series(city)
    return (
        seq
        if city == "capital"
        else [sum(seq[i : i + 24]) for i in range(0, len(seq), 24)]
    )


def blocks(n):
    return [(t, min(WEEK, n - t)) for t in range(HISTORY, n, WEEK)]


def capacity(y):
    return sorted(y[:HISTORY])[math.ceil(0.95 * HISTORY) - 1]


def prediction(y, t, h, mode):
    return {
        "values": y[t - HISTORY : t],
        "period": WEEK,
        "horizon": h,
        "capacity": capacity(y),
        "forecast_mode": mode,
        **({"alert_costs": COST} if mode == "capacity_cost" else {}),
    }


def windows(y):
    return [[[x] for x in y[t : t + 1024]] for t in range(0, len(y), 1024)]


def check_output(out, inputs):
    run = out["execution"]
    require(
        out["status"] == "ok"
        and run["models_loaded"] == run["generative_calls"] == 0
        and 0 < run["peak_tree_rss_kib"] <= LIMITS["max_mib"] * 1024
        and out["evidence"],
        "Execution",
    )
    result = out["result"]
    if "forecast_mode" in inputs:
        a, b = out["evidence"]
        require(
            run["steps"] == CAPS
            and run["steps_used"] == 2
            and a["id"] in b["depends_on"]
            and a["id"] in out["result_evidence"]["forecast"]
            and b["id"] in out["result_evidence"]["capacity_plan"],
            "Evidence",
        )
        f, plan = result["forecast"], result["capacity_plan"]
        point, band, cap = f["forecast"], f["empirical_band"], inputs["capacity"]
        require(
            len(point) == len(band) == inputs["horizon"]
            and all(lo <= x <= hi for x, (lo, hi) in zip(point, band, strict=True))
            and f["period"] == WEEK
            and plan["exceeded_steps"] == [i for i, x in enumerate(point, 1) if x > cap]
            and plan["headroom"] == [cap - x for x in point],
            "Projection",
        )
        return {
            "point": point,
            "band": band,
            "method": f["method"],
            "alert": bool(plan["exceeded_steps"]),
        }
    from tsb_batches import scores

    return {
        "scores": scores(
            out, inputs["anomaly_mode"], list(map(len, inputs["anomaly_windows"]))
        )
    }


async def measure(client, inputs, parity, private):
    forecast = "forecast_mode" in inputs
    policy = LIMITS if forecast else {**LIMITS, "max_steps": 16}
    args = {"inputs": inputs, "policy": policy}
    req = {"capabilities": CAPS if forecast else ["detect_anomalies"], **args}
    plan = await client.tool("preview", request=req)
    field = "forecast_mode" if forecast else "anomaly_mode"
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"][field] == inputs[field],
        "Preview",
    )
    if parity:
        denied = await client.tool(
            "analyze", request={**req, "policy": {**policy, "risk": "critical"}}
        )
        require(
            denied["status"] == "abstain"
            and not denied.get("result")
            and not denied["execution"]["steps"]
            and not denied["execution"]["models_loaded"],
            "Critical refusal",
        )
    start = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - start
    result = check_output(out, inputs)
    checked = []
    for q in PROMPTS if forecast else DETECT:
        other = await client.tool(
            "ask", instruction=q, presentation="diagnostic", **args
        )
        checked.append(
            check_output(other, inputs) == result and other["result"] == out["result"]
        )
    if parity:
        other = await asyncio.to_thread(cli, req)
        require(not any(k in json.dumps(other) for k in private), "CLI disclosure")
        checked.append(
            check_output(other, inputs) == result and other["result"] == out["result"]
        )
    require(all(checked) and 0 < elapsed <= policy["max_seconds"], "Parity or deadline")
    return {
        **result,
        "parity": checked,
        "seconds": elapsed,
        "peak": out["execution"]["peak_tree_rss_kib"],
    }


async def probe(private):
    async with connect({}, private) as client:
        for mode in MODES:
            x = prediction(list(range(HISTORY)), HISTORY, 7, mode)
            r = await measure(client, x, True, private)
            print(mode, r["parity"], r["method"], flush=True)
        for mode in ANOMALIES:
            x = {"anomaly_windows": windows(list(range(1152))), "anomaly_mode": mode}
            r = await measure(client, x, True, private)
            print(mode, r["parity"], flush=True)


def pin():
    from tsb_inventory import DATA, EVALUATOR
    from tsb_review import METRIC

    verify()
    require(digest(DATA / "basic_metrics.py") == EVALUATOR, "VUS evaluator")
    require(os.getenv("MODEL_POOL_CONSUMER") == "mobility", "Consumer")
    scope = {}
    for city, spec in SOURCES.items():
        n = len(daily(city))
        splits = blocks(n)
        require(n == spec["days"] and sum(h for _, h in splits) == n - HISTORY, "Days")
        scope[city] = {
            "origins": len(splits),
            "days": n - HISTORY,
            "partition": seal(splits),
        }
    sizes = list(map(len, windows(series("seoul"))))
    return {
        "protocol": LOCK,
        "sources": SOURCES,
        "population": scope,
        "sizes": sizes,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "mobility.py",
                "mobility_score.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "olm_review.py",
                "tsb_batches.py",
                "tsb_review.py",
                "tsb_score.py",
                "tsb_transfer.py",
                "tsb_inventory.py",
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
        "isolation": network(),
        "engine": fingerprint(),
        "case_seconds": LIMIT,
        "modes": MODES,
        "history": HISTORY,
        "period": WEEK,
        "prompts": PROMPTS,
        "policy": LIMITS,
        "cost": COST,
        "anomalies": ANOMALIES,
        "metric": METRIC,
        "metric_sha256": EVALUATOR,
        "detection_prompts": DETECT,
        "detection_policy": {**LIMITS, "max_steps": 16},
        "forecast": "Independent supplementary evaluation. All daily counts from day.csv or sums of 24 consecutive hourly counts. Include non-operating days. Last 84 days to predict next seven, advance seven, include short final horizon. Capacity = nearest rank 95th percentile of first 84 days, strictly greater peak counts as one alert per horizon. Weekly loss = false alarm + five times misses. Report MAE per day, peak MAE, empirical band coverage, alarm precision and coverage separately. Last value and previous week plus individual rules and leave-one-out per team, scored outside MCP. No parameter tuning or ranking across cities.",
        "detection": "Seoul only. Retrospective for all hourly counts without calendar or labels. Consecutive 1024-row blocks in one batch. Positive label is Functioning Day = No. Compare against zero demand, robust MAD > 3, intersection of positive flags via minimum of IF/0.1 and temporal/6. Hour F1, event overlap and VUS-PR descriptive. Supplemental service state proxy, no TSB credit.",
        "audit": "Isolated process and empty store per city or closure task. Up to 300 seconds per forecast origin including setup and scoring or for the whole retrospective task. Rotate forecast arms. Check discovery, preview, structured MCP and both ask prompts every time. CLI equivalence and critical refusal on first and last origins and closure batch. Costs for the structured calls only. Do not compare concurrent elapsed times as stable latency. Score after all three seals.",
    }


async def generate(key, private):
    start = time.monotonic()
    require(key in KEYS and pin() == json.loads(PLAN.read_text()), "Drift")
    dest = ROOT / key
    dest.mkdir()
    if key == "closures":
        matrix = windows(series("seoul"))
        cases = [
            (0, {k: {"anomaly_windows": matrix, "anomaly_mode": k} for k in ANOMALIES})
        ]
    else:
        y = daily(key)
        cases = [
            (t, {k: prediction(y, t, h, k) for k in MODES}) for t, h in blocks(len(y))
        ]
    files = {}
    async with connect({}, private) as client:
        caps = (await client.tool("capabilities"))["contracts"]
        require(all(c in caps for c in [*CAPS, "detect_anomalies"]), "Discovery")
        overhead = time.monotonic() - start
        for i, (offset, inputs) in enumerate(cases):
            t = time.monotonic()
            arms = list(inputs)
            pivot = i % len(arms)
            results = {}
            for arm in arms[pivot:] + arms[:pivot]:
                results[arm] = await measure(
                    client, inputs[arm], i in (0, len(cases) - 1), private
                )
            path = dest / f"{offset}.json"
            with path.open("x") as stream:
                json.dump(
                    {"elapsed": time.monotonic() - t, "results": results},
                    stream,
                    allow_nan=False,
                )
            files[path.name] = digest(path)
            print(key, i + 1, len(cases), flush=True)
    require(pin() == json.loads(PLAN.read_text()), "Final drift")
    with (dest / "seal").open("x") as stream:
        json.dump(
            {"plan": digest(PLAN), "overhead": overhead, "files": files},
            stream,
            allow_nan=False,
        )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as h,
        patch.dict(os.environ, MODEL_POOL_HOME=h, XDG_RUNTIME_DIR=h),
    ):
        network()
        private = [h, str(ROOT)]
        if sys.argv[1] == "probe":
            asyncio.run(probe(private))
        elif sys.argv[1] == "plan":
            print(json.dumps(pin(), indent=2, allow_nan=False))
        else:
            require(sys.argv[1] == "run", "Command")
            asyncio.run(generate(sys.argv[2], private))
