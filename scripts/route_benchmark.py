"""No-download route, dispatch and contention benchmark for issue #22."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from model_pool_mcp import daily, service
from model_pool_mcp.benchmark import percentile
from model_pool_mcp.contracts import Request
from model_pool_mcp.planner import plan

try:
    from model_pool_mcp.router import RequestEnvelope, Router
except ModuleNotFoundError as exc:
    if exc.name != "model_pool_mcp.router":
        raise
    Router = None

REQUEST = Request(capabilities=["inspect_python"], inputs={"code": "def hello(): pass"})


def fixture_result():
    return {
        "status": "ok",
        "execution": {},
        "result": {"syntax_valid": True},
        "operations": [
            {"capability": "inspect_python", "provenance": {"engine": "fixture"}}
        ],
    }


def fixture_execute(_):
    with service.execution_slot():
        return fixture_result()


def specialist(*_, **kwargs):
    return fixture_result()


def summary(samples):
    return {
        "n": len(samples),
        "p50_ms": round(percentile(samples, 0.50), 6),
        "p95_ms": round(percentile(samples, 0.95), 6),
    }


def measure(operation, count):
    samples = []
    for _ in range(count):
        started = time.perf_counter_ns()
        operation()
        samples.append((time.perf_counter_ns() - started) / 1e6)
    return summary(samples)


def dispatch():
    return service.execute(REQUEST)


def process_peak_rss_kib():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    raise RuntimeError("Linux process RSS high-water mark is unavailable")


def measured_cold(count):
    observations = []
    peaks = []
    for _ in range(count):
        sample = json.loads(
            subprocess.check_output([sys.executable, __file__, "--cold-child"])
        )
        observations.append(sample["dispatch_ms"])
        peaks.append(sample["peak_rss_kib"])
    return {**summary(observations), "parent_peak_rss_kib": max(peaks)}


class FixtureLLM:
    auto = "local"

    @staticmethod
    def select(_):
        return SimpleNamespace(id="local")

    @staticmethod
    def check_features(*_):
        pass

    @staticmethod
    @asynccontextmanager
    async def open(*_):
        yield object()


async def combined(count):
    router = Router(executor=specialist, llm=FixtureLLM())
    envelope = RequestEnvelope(
        specialized=REQUEST,
        chat={
            "model": "auto",
            "messages": [{"role": "user", "content": "Use the analysis"}],
        },
    )
    samples = []
    for _ in range(count):
        started = time.perf_counter_ns()
        async with router.open_chat(envelope) as (result, _):
            assert result.decision.mode == "combined"
        samples.append((time.perf_counter_ns() - started) / 1e6)
    return summary(samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cold-child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as home:
        os.environ["MODEL_POOL_HOME"] = home
        with patch.object(daily.Run, "execute", new=fixture_execute):
            if args.cold_child:
                started = time.perf_counter_ns()
                response = dispatch()
                elapsed = (time.perf_counter_ns() - started) / 1e6
                assert response["status"] == "ok"
                print(
                    json.dumps(
                        {"dispatch_ms": elapsed, "peak_rss_kib": process_peak_rss_kib()}
                    )
                )
                return
            assert dispatch()["status"] == "ok"
            with service.execution_slot():
                assert dispatch()["error"]["code"] == "busy"
                blocked = measure(dispatch, 10000)
            output = {
                "warm_dispatch": measure(dispatch, 10000),
                "held_lock_rejection": blocked,
                "parent_peak_rss_kib": process_peak_rss_kib(),
            }
        output["warm_planner"] = measure(lambda: plan(REQUEST), 2000)
        if Router is not None:
            envelope = RequestEnvelope(specialized=REQUEST)
            router = Router()
            output["warm_router_selection"] = measure(
                lambda: router.decide(envelope), 20000
            )
        peaks = []

        def real_worker():
            response = dispatch()
            assert response["status"] == "ok", response
            peaks.append(response["operations"][0]["peak_worker_rss_kib"])

        output["real_ast_worker"] = {
            **measure(real_worker, 30),
            "worker_peak_rss_kib": max(peaks),
        }
        if Router is not None:
            output["combined_fixture"] = asyncio.run(combined(1000))
        output["cold_dispatch"] = measured_cold(30)
        print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
