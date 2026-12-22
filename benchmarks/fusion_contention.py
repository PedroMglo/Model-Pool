"""Queue crossover with sealed HINT3 rankings and a separate E5 consumer."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import hint_trial
import hint_vectors
import minds_replay
import mixed_queue
import psutil
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from isolation_inference import denied
from isolation_probe import VERSION, connect
from isolation_soak import MARKERS
from squad_context import read

import model_pool_mcp
from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PLAN = HERE / "fusion-contention-plan.json"
SOURCE = HERE / "results/hint.json"
INSTALL = HERE / "results/offline-parallelrank.json"
ORDER = [False, True, True, False]
SIZE = 300
OWNER = ["embedding-probe", "review-probe"]
EXCLUDE = ["rerank", "embed"]
BUDGET = 180


def config(native, i):
    return {
        "MODEL_POOL_CONSUMER": OWNER[i],
        "MODEL_POOL_EXCLUDE": EXCLUDE[i],
        "MODEL_POOL_NATIVE_SLOT": str(int(native)),
        "MODEL_POOL_WAIT_MS": "0",
        "MODEL_POOL_QUEUE_MS": "15000",
        "MODEL_POOL_QUEUE_PER_CONSUMER": "1",
    }


def cases():
    report = read(SOURCE)
    require(report["file"] == digest(hint_trial.FILE), "HINT3 inputs")
    data = read(hint_trial.FILE)
    require(
        data["plan"] == report["plan"] == digest(hint_trial.PLAN),
        "Judgments-free positions",
    )
    rows = []
    for service, (size, count) in hint_vectors.SIZES.items():
        queries = data["results"]["team"][service]
        require(len(queries) == count, "Queries")
        for q, row in queries.items():
            scope = seal([data["plan"], service, size, q])
            spec = {
                "size": size,
                "limit": 8,
                "reserve": False,
                "lists": [
                    {"positions": row[k], "scope": scope} for k in ("lex", "dense")
                ],
            }
            req = {
                "language": "en",
                "policy": minds_replay.POLICY,
                "capabilities": ["rerank"],
                "inputs": {"retrieval_mode": "rank_fusion", "rank_fusion": spec},
            }
            rows.append((req, row["pair"]))
    require(len(rows) == 2371, "Full population")
    return sorted(rows, key=lambda r: seal(r[0]))


def plan(rows):
    verify()
    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix))
        and tree(package) == tree(HERE.parent / "src/model_pool_mcp"),
        "Installed code",
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "server": VERSION,
        "installation": digest(INSTALL),
        "wheel": read(INSTALL)["installation"]["candidate"]["wheel"],
        "package": seal(tree(package)),
        "prior": digest(SOURCE),
        "requests": seal(rows),
        "count": len(rows),
        "load": seal(mixed_queue.request(0, True)),
        "order": ORDER,
        "arms": [[config(v, i) for i in range(2)] for v in (False, True)],
        "batch": SIZE,
        "seconds_per_run": BUDGET,
        "model": read(hint_vectors.PLAN)["model"],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "fusion_contention.py",
                "mixed_queue.py",
                "minds_replay.py",
                "isolation_probe.py",
                "isolation_inference.py",
                "isolation_soak.py",
                "saturation.py",
                "hint_trial.py",
                "hint_vectors.py",
            )
        },
        "machine": seal(
            [
                sorted(os.sched_getaffinity(0)),
                Path("/proc/meminfo").read_text().splitlines()[0],
            ]
        ),
        "design": "Same local store per two-consumer run. One E5 batch per block, fixed synthetic background load from mixed_queue. Wait for live child then process up to 300 rank-only requests serially. Include drain of both consumers. Each timed arm starts from a fresh pair of servers. One warm-up and rejection checks outside timing. No substitution or retries.",
        "criterion": "Compare first waits and wall time in both adjacent reversed pairs. Require fewer seconds and lower first-request p95 in both, unchanged ranking and load outputs, zero busy failures, successful policy separation and no private markers in peer responses or logs. Record E5 latency independently. Operational diagnostic only, never automatic promotion.",
    }


def summary(times):
    ordered = sorted(times)
    return {
        "n": len(times),
        "p50": ordered[math.ceil(0.5 * len(times)) - 1],
        "p95": ordered[math.ceil(0.95 * len(times)) - 1],
        "max": ordered[-1],
    }


async def serve_block(clients, block, heavy, signature):
    worker, reviewer = clients
    proc = psutil.Process(worker.process.pid)
    require(not proc.children(), "Previous worker")
    start = time.monotonic()
    await worker.send(
        "tools/call", {"name": "analyze", "arguments": {"request": heavy}}
    )
    while not proc.children():
        require(time.monotonic() - start < 10, "No live embedding worker")
        await asyncio.sleep(0.003)

    async def finish():
        response = (await worker.receive())["result"]
        end = time.monotonic()
        require(not response["isError"], "Transport")
        out = response["structuredContent"]
        sig, _, peak = mixed_queue.check_output(out, mixed_queue.BATCH)
        require(
            signature == sig and out["execution"]["rss_scope"] == "worker_tree_only",
            "Concurrent embedding",
        )
        return end, peak

    async def search():
        elapsed = []
        for req, expected in block:
            t = time.monotonic()
            out = await reviewer.tool("analyze", request=req)
            elapsed.append(time.monotonic() - t)
            minds_replay.audit(out, req, expected)
            require(
                out["execution"]["rss_scope"] == "worker_tree_only"
                and out["execution"]["peak_tree_rss_kib"] == 0
                and out["operations"][0]["peak_worker_rss_kib"] is None,
                "Unexpected worker",
            )
        return elapsed

    (end, peak), times = await asyncio.gather(finish(), search())
    return times, end - start, peak


async def round_trip(native, rows, model):
    settings = [config(native, i) for i in range(2)]
    heavy = mixed_queue.request(0, True)
    with (
        tempfile.TemporaryDirectory() as td,
        tempfile.TemporaryFile() as logs,
        patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
    ):
        models = Path(td) / "models"
        models.mkdir()
        (models / hint_vectors.MODEL).symlink_to(model)
        state = verify_artifacts(hint_vectors.MODEL)
        require(
            state["status"] == "ok" and state["revision"] == read(PLAN)["model"],
            "E5 revision",
        )
        keys = [req["inputs"]["rank_fusion"]["lists"][0]["scope"] for req, _ in rows]
        private = [td, str(HERE.parent)]
        versions = []
        for env in settings:
            with patch.dict(os.environ, **env):
                versions.append(fingerprint())
        launch = asyncio.create_subprocess_exec

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=logs, **kwargs)

        async with (
            connect_logged(settings[0], private + keys, logged) as worker,
            connect_logged(settings[1], private + MARKERS, logged) as reviewer,
        ):
            clients = [worker, reviewer]
            for i, c in enumerate(clients):
                admission = (await c.tool("capabilities"))["admission"]
                require(
                    admission["exclude"] == [EXCLUDE[i]]
                    and admission["native_slot"] == native
                    and admission["queue_ms"] == 15000
                    and admission["queue_per_consumer"],
                    "Launcher",
                )
            req, expected = rows[0]
            denied(await reviewer.tool("analyze", request=heavy), "excluded")
            # The worker must not return any private scope even when denied.
            denied(await worker.tool("analyze", request=req), "excluded")
            for c, job, slot in (
                (worker, heavy, "shared"),
                (reviewer, req, "native" if native else "shared"),
            ):
                out = await c.tool("preview", request=job)
                require(
                    out["status"] == "preview"
                    and out["planning"]["execution_slot"] == slot
                    and not out["execution"]["steps_used"],
                    "Plan",
                )
            sig, _, _ = mixed_queue.check_output(
                await worker.tool("analyze", request=heavy), mixed_queue.BATCH
            )
            minds_replay.audit(
                await reviewer.tool("analyze", request=req), req, expected
            )
            latencies, first, model_times, peaks = [], [], [], []
            start = time.monotonic()
            for offset in range(0, len(rows), SIZE):
                times, seconds, peak = await serve_block(
                    clients, rows[offset : offset + SIZE], heavy, sig
                )
                first.append(times[0])
                latencies.extend(times)
                model_times.append(seconds)
                peaks.append(peak)
            wall = time.monotonic() - start
        logs.seek(0)
        raw = logs.read()
        require(
            not any(s.encode() in raw for s in private + MARKERS + keys),
            "Private marker in logs",
        )
        for env, v in zip(settings, versions, strict=True):
            with patch.dict(os.environ, **env):
                require(fingerprint() == v, "Changed engine")
        require(wall <= BUDGET and len(latencies) == len(rows), "Complete run")
        return {
            "native": native,
            "seconds": wall,
            "load": sig,
            "engines": versions,
            "fusion": summary(latencies),
            "first": summary(first),
            "embedding": summary(model_times),
            "worker_peak_kib": max(peaks),
            "denials": 2,
            "log_bytes": len(raw),
        }


def connect_logged(env, private, launch):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def session():
        with patch.object(asyncio, "create_subprocess_exec", launch):
            async with connect(env, private) as client:
                yield client

    return session()


async def run(rows):
    require(plan(rows) == read(PLAN), "Plan")
    model = (root() / "models" / hint_vectors.MODEL).resolve(strict=True)
    stats = [await round_trip(v, rows, model) for v in ORDER]
    require(
        len({s["load"] for s in stats}) == 1 and plan(cases()) == read(PLAN), "Drift"
    )
    pairs = [
        {
            "seconds_saved": stats[a]["seconds"] - stats[b]["seconds"],
            "first_p95_saved": stats[a]["first"]["p95"] - stats[b]["first"]["p95"],
            "e5_p95_change": stats[b]["embedding"]["p95"]
            - stats[a]["embedding"]["p95"],
        }
        for a, b in ((0, 1), (3, 2))
    ]
    return {
        "plan": digest(PLAN),
        "runs": stats,
        "pairs": pairs,
        "signal": all(
            p["seconds_saved"] > 0 and p["first_p95_saved"] > 0 for p in pairs
        ),
        "promotion": False,
        "scope": "Operational crossover only. Live-child synchronization, no separate host, no fairness or quality guarantee. Log and peer marker checks cover the tested canaries only.",
    }


if __name__ == "__main__":
    rows = cases()
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan(rows))
    elif sys.argv[1:] == ["run"]:
        print(
            json.dumps(
                asyncio.run(run(rows)), sort_keys=True, allow_nan=False, indent=2
            )
        )
    else:
        raise SystemExit("Expected pin or run")
