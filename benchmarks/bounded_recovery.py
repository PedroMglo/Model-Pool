"""Drop a blocked test subprocess, revoke its grant, and check the next call."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import request
from squad_context import read
from stdio_start import ROOT

from examples.bounded_client import LIMIT, LocalPool, SessionFailure
from model_pool_mcp.references import grant, revoke


class Trial(LocalPool):
    def __init__(self, folder, change_policy):
        super().__init__(timeout=4, grace=0.5)
        self.trigger = folder / "interrupt"
        self.change_policy = change_policy
        self.commands = []

    async def _spawn(self):
        if self.sessions:
            if self.change_policy:
                self._env["MODEL_POOL_EXCLUDE"] = "count"
            return await super()._spawn()
        return await asyncio.create_subprocess_exec(
            sys.executable,
            HERE / "stdio_continuity.py",
            "child",
            env={**self._env, "MODEL_POOL_TEST_TRIGGER": str(self.trigger)},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=LIMIT,
        )

    async def _exchange(self, method, params, *, task=False):
        if task:
            self.commands.append((self.sessions, params["name"]))
        return await super()._exchange(method, params, task=task)


async def exercise(folder, case):
    path = folder / "words.txt"
    path.write_text("synthetic-content first exercise")
    token = grant(path)["file_ref"]
    released = []
    async with Trial(folder, case == "policy") as pool:

        def release(key):
            released.append(pool._proc is not None and pool._proc.returncode is None)
            revoke(key)

        with pool.lease(token, release):
            valid = await pool.call("analyze", request=request(token))
            require(
                valid["status"] == "ok"
                and valid["result"]["words"] == 3
                and valid["result_evidence"],
                "Healthy call",
            )
            before = pool.sequence
            first = pool._proc
            if case == "rejected":
                operation = pool.call(
                    "analyze",
                    request={"inputs": {"file_type": "synthetic-private-input"}},
                )
            else:
                pool.trigger.touch(exist_ok=False)
                pool.timeout = 2
                operation = pool.call("analyze", request=request(token))
            task = asyncio.create_task(operation)
            if case == "cancel":
                async with asyncio.timeout(1):
                    while not pool.trigger.with_suffix(".events").exists():
                        await asyncio.sleep(0.01)
                task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                require(case == "cancel", "Cancellation")
                outcome = "cancelled"
            except SessionFailure as exc:
                outcome = exc.outcome
                expected = (
                    ("rejected", "tool_error")
                    if case == "rejected"
                    else ("unknown", "timeout")
                )
                require(
                    (outcome, exc.cause) == expected
                    and exc.phase == "analyze"
                    and exc.number == before + 1
                    and all(
                        x not in str(exc)
                        for x in (token, "synthetic-private-input", str(folder))
                    ),
                    "First failure",
                )
            else:
                raise ValueError("Expected a failed request")
            cleanup = pool.last_cleanup
            require(
                first.returncode is not None
                and released == [True]
                and not pool.revocation_failed
                and pool.commands == [(1, "analyze")] * 2
                and pool.sequence == before + 1
                and pool.sessions == 1
                and pool._proc is None,
                "Lease or replay",
            )
        if case != "rejected":
            require(
                "denied"
                in pool.trigger.with_suffix(".events").read_text().splitlines(),
                "Interruption",
            )
        pool.timeout = 5
        if case == "policy":
            try:
                await pool.call("analyze", request=request(token))
            except SessionFailure as exc:
                require(
                    exc.phase == "discovery"
                    and exc.outcome == "not_sent"
                    and len(pool.commands) == 2
                    and pool.sessions == 1
                    and pool._proc is None,
                    "Policy drift",
                )
            else:
                raise ValueError("Unexpected policy accepted")
            after = "not_sent"
        else:
            stale = await pool.call("analyze", request=request(token))
            require(
                stale["error"]["code"] == "invalid_reference"
                and not stale["failure_trace"]["charged_steps"],
                "Stale",
            )
            path.write_text("fresh data")
            with pool.lease(grant(path)["file_ref"], revoke) as fresh:
                answer = await pool.call("analyze", request=request(fresh))
                require(
                    answer["status"] == "ok"
                    and answer["result"]["words"] == 2
                    and answer["result_evidence"]
                    and pool.sessions == 2
                    and pool.commands[2:] == [(2, "analyze")] * 2,
                    "Fresh request",
                )
            after = "revoked_then_new"
    require(pool.last_cleanup == "exited", "Shutdown")
    return {
        "failure": outcome,
        "cleanup": cleanup,
        "revoked_before_close": released[0],
        "next": after,
        "accepted_sessions": pool.sessions,
        "explicit_calls": len(pool.commands),
    }


async def run():
    verify()
    isolation = network()
    wheel = ROOT / "rebuilt-codecname/model_pool_mcp-0.5.1-py3-none-any.whl"
    record = read(HERE / "results/offline-codecname.json")
    check_install(wheel, record["installation"]["candidate"]["wheel"])
    trials = {}
    for case in ("deadline", "cancel", "rejected", "policy"):
        with (
            tempfile.TemporaryDirectory(dir=ROOT / "codecname") as td,
            patch.dict(
                os.environ,
                XDG_RUNTIME_DIR=td,
                MODEL_POOL_HOME=td,
                MODEL_POOL_CONSUMER="bounded-recovery",
            ),
        ):
            async with asyncio.timeout(24):
                trials[case] = await exercise(Path(td), case)
    return {
        "protocol": LOCK,
        "network": isolation,
        "wheel": digest(wheel),
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "examples/bounded_client.py",
                "benchmarks/bounded_recovery.py",
                "benchmarks/stdio_continuity.py",
                "benchmarks/isolation_probe.py",
                "benchmarks/stdio_start.py",
            )
        },
        "trials": trials,
        "scope": "Local single-flight client, deterministic word counts. Simulated loss in the first server only. No replay. A stale-grant check is an explicit new request. No claim for remote consumers or attached workers.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
