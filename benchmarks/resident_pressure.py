"""Compare identical local MCP traffic with and without a separate CPU consumer."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from mixed_queue import exercise
from model_pool_mcp.catalog import root

# One process outside the Model Pool queue. Report usage before exiting so an
# empty or throttled load cannot be mistaken for a full resident CPU workload.
LOAD = """
import json
import signal
import time

start = time.process_time()
def stop(*_):
    print(json.dumps({"cpu_seconds": time.process_time() - start}), flush=True)
    raise SystemExit(0)

signal.signal(signal.SIGTERM, stop)
print("ready", flush=True)
while True:
    sum(range(20000))
"""
SCHEDULE = (False, True, True, False)


@contextmanager
def resident_load(telemetry):
    with subprocess.Popen(
        [sys.executable, "-c", LOAD],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as process:
        try:
            require(process.stdout.readline().strip() == "ready", "CPU load startup")
            started = time.monotonic()
            yield
        finally:
            process.terminate()
            try:
                output, _ = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            require(process.returncode == 0, "CPU load cleanup")
            telemetry.update(
                json.loads(output), wall_seconds=time.monotonic() - started
            )


async def run(seconds):
    verify()
    isolation = network()
    model = (root() / "models/e5-small").resolve(strict=True)
    previous = os.sched_getaffinity(0)
    # Pin clients, workers and the optional resident process to the same core.
    os.sched_setaffinity(0, {min(previous)})
    try:
        cases = []
        for enabled in SCHEDULE:
            telemetry = {}
            with resident_load(telemetry) if enabled else nullcontext():
                result = await exercise(model, queue=1, heavy=0, duration=seconds)
            if enabled:
                require(
                    telemetry["cpu_seconds"] >= seconds * 0.20,
                    "The resident process did not receive enough CPU time",
                )
            require(
                all(row["served"] for row in result["consumers"]), "Starved consumer"
            )
            cases.append(
                {"resident_load": enabled, "load": telemetry or None, **result}
            )
    finally:
        os.sched_setaffinity(0, previous)
    require(network() == isolation, "Network changed")
    result = {
        "adapter": digest(Path(__file__)),
        "traffic": digest(HERE / "mixed_queue.py"),
        "protocol": LOCK,
        "isolation": isolation,
        "shared_logical_cpus": 1,
        "observed_seconds_per_case": seconds,
        "cases": cases,
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=30)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 180:
        parser.error("Choose an observation window between 10 and 180 seconds")
    print(json.dumps(asyncio.run(run(args.seconds)), indent=2, allow_nan=False))
