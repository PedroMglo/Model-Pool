"""Meter review over MCP. Seal every answer before looking at future outcomes."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import energy_transfer as energy
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from price_windows import SHA, WHEEL

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/meterask"
PLAN = HERE / "meter-plan.json"
REPORT = HERE / "results/meter.json"
POLICY = {"max_seconds": 20, "max_mib": 1024, "max_steps": 2, "max_threads": 1}
CASE = 60
SERIES = {"tetouan": "zone1", "steel": "steel"}
STARTS = [960 + 480 * i + (i % 4) * 6 for i in range(16)]
PROMPTS = {
    "forecast": {
        "pt": [
            "Prevê o consumo nas próximas 6 horas.",
            "Faz uma previsão de consumo horário.",
            "Qual é a previsão para as próximas 6 horas?",
            "Previsão da procura de energia para o turno seguinte.",
        ],
        "en": [
            "Forecast consumption for the next 6 hours.",
            "Predict hourly consumption.",
            "What is the forecast for the next 6 hours?",
            "Forecast energy demand for the next shift.",
        ],
    },
    "capacity_plan": {
        "pt": [
            "Calcula a folga de capacidade para as próximas 6 horas.",
            "Planeamento de capacidade para o turno seguinte.",
            "Ajuda a planear capacidade para as próximas 6 horas.",
            "Qual é a folga de capacidade neste horizonte?",
        ],
        "en": [
            "Calculate headroom for the next 6 hours.",
            "Capacity planning for the next shift.",
            "Prepare a capacity plan for the next 6 hours.",
            "How much headroom is available over this horizon?",
        ],
    },
    "estimate_rate": {
        "pt": [
            "Estima a taxa posterior de excessos.",
            "Qual é a distribuição posterior da taxa de excesso?",
            "Estimativa bayesiana da probabilidade de ultrapassar o limite.",
            "Faz uma análise bayesiana destas ocorrências.",
        ],
        "en": [
            "Estimate the posterior rate of excesses.",
            "What is the posterior distribution of the excess rate?",
            "Bayesian estimate of the probability of exceeding the limit.",
            "Run a Bayesian analysis on these events.",
        ],
    },
    "anomalies": {
        "pt": [
            "Procura valores atípicos no consumo.",
            "Quais são as anomalias neste histórico?",
            "Identifica leituras atípicas de energia.",
            "Há anomalias nos dados do contador?",
        ],
        "en": [
            "Find outliers in consumption.",
            "What anomalies are in this history?",
            "Identify outliers in energy readings.",
            "Are there anomalies in the meter data?",
        ],
    },
    "detect_anomalies": {
        "pt": [
            "Procura anomalias temporais no consumo.",
            "Há anomalias na sequência horária?",
            "Deteta anomalias temporais nas leituras.",
            "Identifica anomalias no histórico do contador.",
        ],
        "en": [
            "Find temporal anomalies in consumption.",
            "Are there anomalies in the hourly sequence?",
            "Detect temporal anomalies in the readings.",
            "Identify anomalies in the meter history.",
        ],
    },
}
GOALS = {"estimate_rate": "posterior", "detect_anomalies": "anomalies"}


def steps(cap):
    return ["forecast", cap] if cap == "capacity_plan" else [cap]


def inputs(history, capacity, cap, fault):
    data = list(history)
    require(
        len(data) == 96 and (not fault or cap in ("anomalies", "detect_anomalies")),
        "Window",
    )
    if fault:
        data[48] = 10 * max(data)
    if cap == "detect_anomalies":
        return {"matrix": [[v] for v in data], "anomaly_mode": "temporal"}
    if cap == "estimate_rate":
        return {"values": [int(v > capacity) for v in data]}
    if cap == "anomalies":
        return {"values": data}
    return {
        "values": data,
        "period": 24,
        "horizon": 6,
        **({"capacity": capacity} if cap == "capacity_plan" else {}),
    }


def tasks(grid):
    for origin, name in SERIES.items():
        series = grid[name]
        cap = energy.threshold(series)
        for i, t in enumerate(STARTS):
            for kind in PROMPTS:
                for fault in (
                    [False, True]
                    if kind in ("anomalies", "detect_anomalies")
                    else [False]
                ):
                    yield (
                        [origin, i, kind, fault],
                        inputs(series[t - 96 : t], cap, kind, fault),
                    )


def pin(grid):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "meter-ask", "Consumer")
    return {
        "protocol": LOCK,
        "policy": POLICY,
        "case_seconds": CASE,
        "prompts": PROMPTS,
        "starts": STARTS,
        "series": SERIES,
        "sources": energy.SOURCES,
        "requests": seal(list(tasks(grid))),
        "worker_wheel": SHA,
        "installed_files": check_install(WHEEL, SHA),
        "engine": fingerprint(),
        "network": network(),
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
        "files": {
            f: digest(HERE / f)
            for f in (
                "meter_trial.py",
                "meter_score.py",
                "energy_transfer.py",
                "price_windows.py",
                "context_migration.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "math_titles.py",
                "horizon_trial.py",
                "disconnected_trial.py",
            )
        },
        "design": "Diagnostic replay. Reuse verified UCI hourly series. First 840 observations define nearest-rank 95th percentile. Disjoint 96-hour histories, 6-hour futures, four rotating prompts per operation. Independent PT then EN sessions. Ask preview and actual, critical refusal per new phrasing. Both plans and execution steps must agree. Record language separately. Forecast MAE vs last and previous day. Any point excess vs actual and previous day. Independently check capacity arithmetic, uniform-prior posterior via binomial tail, and native Tukey. For both detectors only count additional flags at a deliberately corrupted index absent in the original. Other flags are not known errors. No automatic actions or promotion.",
    }


async def query(client, key, data, lang):
    _, i, cap, fault = key
    args = {
        "instruction": PROMPTS[cap][lang][i % 4],
        "inputs": data,
        "presentation": "diagnostic",
    }
    start = time.monotonic()
    if i < 4 and not fault:
        deny = await client.tool("ask", **args, policy={**POLICY, "risk": "critical"})
        require(
            deny["status"] in ("abstain", "clarify")
            and not deny.get("result")
            and not deny["execution"]["steps"]
            and not deny["execution"]["models_loaded"]
            and not deny["execution"]["generative_calls"],
            "Critical execution",
        )
    preview = await client.tool("ask", **args, policy=POLICY, preview=True)
    require(
        not preview["execution"]["steps"]
        and not preview["execution"]["models_loaded"]
        and not preview["execution"]["generative_calls"],
        "Preview work",
    )
    before = time.monotonic()
    out = await client.tool("ask", **args, policy=POLICY)
    end = time.monotonic()
    peak = int(
        next(
            s.split()[1]
            for s in Path(f"/proc/{client.process.pid}/status").read_text().splitlines()
            if s.startswith("VmHWM:")
        )
    )
    ex = out["execution"]
    require(
        ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["steps_used"] <= 2
        and 0 < end - before < POLICY["max_seconds"]
        and end - start < CASE
        and max(peak, ex["peak_tree_rss_kib"]) <= 1024**2,
        "Resource limit",
    )
    return {
        "key": key,
        "input": seal(data),
        "preview": preview,
        "out": out,
        "wall": end - before,
        "case": end - start,
        "peak": max(peak, ex["peak_tree_rss_kib"]),
    }


async def run(grid, plan):
    require(plan == json.loads(PLAN.read_text()), "Plan changed")
    files = {}
    for lang in ("pt", "en"):
        events = ROOT / (lang + ".events")
        require(not events.exists(), "Existing run")
        rows = []
        with observe(events):
            async with connect(
                {}, [str(HERE.parent), "private_meter_marker"]
            ) as client:
                for key, data in tasks(grid):
                    async with asyncio.timeout(CASE):
                        rows.append(await query(client, key, data, lang))
                    if len(rows) % 28 == 0:
                        print(lang, len(rows), flush=True)
        counts = Counter(events.read_text().splitlines())
        require(
            set(counts) == {"started", "worker", "server"}
            and counts["server"] == 1
            and counts["started"] == 1 + counts["worker"],
            "Observer",
        )
        path = ROOT / (lang + ".json")
        save(path, rows)
        files[lang] = {"hash": digest(path), "events": dict(counts)}
    require(plan == pin(energy.load()), "Environment drift")
    save(ROOT / "commit.json", {"plan": digest(PLAN), "files": files})


if __name__ == "__main__":
    grid = energy.load()
    plan = pin(grid)
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan)
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run(grid, plan))
