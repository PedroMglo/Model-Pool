"""One instrumented stdio process, one ordinary peer, shared local admission."""

import asyncio
import json
import os
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import bitext
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_inference import denied, job, result
from isolation_probe import VERSION, connect, request
from isolation_soak import MARKERS, NAMES

from model_pool_mcp import resources, service
from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

LIMIT = 3500
FAULTS = ("tree", "exit", "late")


def instrumented():
    from model_pool_mcp.server import main

    original = service.supervise
    sample = resources.tree_kib
    seen = set()

    def supervise(proc, data, timeout, budget, reserve, **options):
        mode = (root() / "mode").read_text()
        if mode not in FAULTS or mode in seen:
            return original(proc, data, timeout, budget, reserve, **options)
        seen.add(mode)
        # Only the single new process created by this disposable server.
        # Wait for the ordinary peer's queue ticket before supplying input.
        (root() / f"{mode}-started").touch()
        until = time.monotonic() + 5
        while not any((root() / "execution.queue").glob("wait-*")):
            if time.monotonic() >= until:
                return original(proc, data, timeout, budget, reserve, **options)
            time.sleep(0.005)
        (root() / f"{mode}-queued").touch()

        def reading(pid):
            if pid == proc.pid and proc.poll() is None:
                if mode == "tree":
                    return budget * 1024 + 1
                if mode == "exit":
                    proc.terminate()
            return sample(pid)

        with patch.object(resources, "tree_kib", reading):
            stdout, stderr, peak = original(
                proc, data, timeout, budget, reserve, **options
            )
        if mode == "late":
            payload = json.loads(stdout)
            require("result" in payload, "No worker response")
            payload["peak_worker_rss_kib"] = budget * 1024 + 1
            stdout = json.dumps(payload)
        return stdout, stderr, peak

    with patch.object(service, "supervise", supervise):
        main()


async def trial(home, logs, private):
    launch = asyncio.create_subprocess_exec

    async def logged(executable, *args, **kw):
        if kw["env"]["MODEL_POOL_CONSUMER"] == NAMES[0]:
            args = (str(Path(__file__).resolve()), "instrumented")
        return await launch(executable, *args, stderr=logs, **kw)

    settings = [
        {"MODEL_POOL_CONSUMER": name, "MODEL_POOL_EXCLUDE": exclude}
        for name, exclude in zip(NAMES[:2], ("stats", "literal"), strict=True)
    ]
    tokens, versions = [], []
    for i, env in enumerate(settings):
        with patch.dict(os.environ, **env):
            path = home / f"case-{i}.txt"
            path.write_text(" ".join([MARKERS[i]] * (2 + i)))
            tokens.append(grant(path, ttl=300)["file_ref"])
            versions.append(fingerprint())
    private.extend(tokens)
    mode = home / "mode"
    mode.write_text("control")
    query = {
        "capabilities": ["rerank"],
        "inputs": {
            "query": "noite",
            "passages": ["Morning", "Night", "Ferry"],
            "retrieval_mode": "cooperative",
        },
        "policy": {
            "max_mib": LIMIT,
            "max_steps": 3,
            "max_threads": 1,
            "max_seconds": 60,
        },
    }
    peer_job = job(1, tokens[1])
    rows = {}
    async with connect_pair(logged, settings, private) as (a, b):
        for session, env in zip((a, b), settings, strict=True):
            info = (await session.tool("capabilities"))["admission"]
            require(
                info["queue_ms"] == 15000
                and info["queue_per_consumer"]
                and info["exclude"] == [env["MODEL_POOL_EXCLUDE"]],
                "Admission",
            )
        expected = result(await b.tool("analyze", request=peer_job), 1)

        async def ranking():
            out = await a.tool("analyze", request=query)
            require(
                out["status"] == "ok"
                and out["result"]["participants"] == list(bitext.ENCODERS)
                and out["execution"]["models_loaded"] == 2,
                "Team control",
            )
            return seal(out["result"])

        control = await ranking()
        for fault in FAULTS:
            mode.write_text(fault)
            await a.send(
                "tools/call", {"name": "analyze", "arguments": {"request": query}}
            )
            deadline = time.monotonic() + 10
            while not (home / f"{fault}-started").exists():
                require(time.monotonic() < deadline, "Missing worker")
                await asyncio.sleep(0.005)
            reply, other = await asyncio.gather(
                a.receive(), b.tool("analyze", request=peer_job)
            )
            require((home / f"{fault}-queued").exists(), "No observed peer ticket")
            require(not reply["result"]["isError"], "Transport error")
            out = reply["result"]["structuredContent"]
            code = "worker_failure" if fault == "exit" else "resource_budget"
            trace = out["failure_trace"]
            require(
                out["status"] == "error"
                and out["error"]["code"] == code
                and trace["worker_attempts"] == 1
                and not out.get("evidence")
                and not out.get("result")
                and out["execution"]["models_loaded"] is None,
                "Uncontained fault",
            )
            if fault != "exit":
                require(
                    out["execution"]["memory_failure"]["cause"]
                    == ("worker" if fault == "late" else "tree"),
                    "Wrong cause",
                )
            require(result(other, 1) == expected, "Peer drift")
            require(await ranking() == control, "Recovery drift")
            for i, session in enumerate((a, b)):
                denied(
                    await session.tool("analyze", request=request(tokens[1 - i])),
                    "invalid_reference",
                )
                own = await session.tool("analyze", request=request(tokens[i]))
                require(
                    own["status"] == "ok" and own["result"]["words"] == 2 + i,
                    "Grant drift",
                )
            require(not any(home.glob("*.queue/wait-*")), "Ticket left")
            rows[fault] = {
                "failure": code,
                "worker_attempts": trace["worker_attempts"],
                "peer_ticket_seen": True,
                "peer_equal": True,
                "recovery_equal": True,
                "cross_denied": 2,
                "own_ok": 2,
            }
        for token, env, session in zip(tokens, settings, (a, b), strict=True):
            with patch.dict(os.environ, **env):
                revoke(token)
            denied(
                await session.tool("analyze", request=request(token)),
                "invalid_reference",
            )
    return versions, rows


@asynccontextmanager
async def connect_pair(logged, settings, private):
    with patch.object(asyncio, "create_subprocess_exec", logged):
        async with (
            connect(settings[0], private) as a,
            connect(settings[1], private) as b,
        ):
            yield a, b


async def run():
    offline = network()
    verify()
    with (
        bitext.store(bitext.ENCODERS) as home,
        tempfile.TemporaryFile() as logs,
        patch.dict(
            os.environ,
            XDG_RUNTIME_DIR=str(home),
            MODEL_POOL_QUEUE_MS="15000",
            MODEL_POOL_QUEUE_PER_CONSUMER="1",
            MODEL_POOL_WAIT_MS="0",
        ),
    ):
        pins = {}
        for name in bitext.ENCODERS:
            info = verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == bitext.PINS[name],
                "Weights",
            )
            pins[name] = info["revision"]
        private = [str(home), *MARKERS]
        versions, rows = await trial(home, logs, private)
        logs.seek(0)
        data = logs.read()
        require(
            all(s.encode() not in data for s in private), "Private marker in stderr"
        )
    return {
        "protocol": LOCK,
        "stdio": VERSION,
        "isolation": offline,
        "script": digest(HERE / "budget_queue.py"),
        "engines": versions,
        "models": pins,
        "rows": rows,
        "revoked_denied": 2,
        "marker_hits": 0,
        "scope": "Two local persistent stdio servers with one shared execution lock. Fault injection confined to the first process after the peer queues. Marker and serial equality checks only.",
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["instrumented"]:
        instrumented()
    else:
        print(json.dumps(asyncio.run(run()), indent=2))
