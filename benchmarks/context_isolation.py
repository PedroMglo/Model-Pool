"""Exercise context expansion, cancellation and revocation over two real stdio scopes."""

import asyncio
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import psutil
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import VERSION, connect
from mmlong_rank import research
from retrieval_diagnostic import PINS

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

MARKERS = ("misty-albatross", "crimson-kestrel")
SCOPES = (
    {"MODEL_POOL_CONSUMER": "reader", "MODEL_POOL_EXCLUDE": "stats"},
    {"MODEL_POOL_CONSUMER": "index", "MODEL_POOL_EXCLUDE": "embed"},
)
POLICY = {
    "max_seconds": 45,
    "max_mib": 2600,
    "max_threads": 1,
    "max_steps": 2,
    "exclude_models": ["e5-small"],
    "include_intermediate": True,
}


def job(token):
    return {
        "capabilities": ["rerank"],
        "file_ref": token,
        "language": "en",
        "inputs": {
            "query": "navigation lighthouse",
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
            "context_size": 3,
        },
        "policy": POLICY,
    }


def issue(path, scope):
    with patch.dict(os.environ, **scope):
        return grant(path, ttl=600)["file_ref"]


def withdraw(token, scope):
    with patch.dict(os.environ, **scope):
        revoke(token)


def denied(out, reason):
    require(
        out["status"] == "error"
        and out["error"]["code"] == reason
        and not out.get("result")
        and not out.get("operations")
        and not out.get("evidence")
        and not out["execution"]["generative_calls"],
        "Unexpected admission or exposed context",
    )


def check(out, index):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["models_loaded"] == 1 - index
        and ex["steps_used"] == 2 - index
        and not ex["generative_calls"]
        and out["result_evidence"]["rerank"],
        "Policy accounting",
    )
    result = out["result"]
    context = result["context"]
    require(
        context["anchors"] == [9]
        and [p["index"] for p in context["passages"]] == [8, 9, 10]
        and all(MARKERS[index] in p["text"] for p in context["passages"]),
        "Wrong neighbours",
    )
    require(
        result["participants"]
        == (["bm25"] if index else ["bm25", "paraphrase-minilm"]),
        "Retrievers",
    )
    if index:
        require(set(result["skipped"].values()) == {"excluded"}, "Unexpected encoder")
        return 0
    ev = next(r for r in out["evidence"] if r["capability"] == "embed")
    counts = ev["location"]["fragment_counts"]
    require(
        len(counts) == 20
        and min(counts) > 1
        and ev["provenance"]["split_passages"] == 20
        and ev["provenance"]["revision"] == PINS["paraphrase-minilm"],
        "Pooling",
    )
    return sum(counts)


async def active(session, req):
    await session.send("tools/call", {"name": "analyze", "arguments": {"request": req}})
    proc = psutil.Process(session.process.pid)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        children = proc.children()
        if children:
            worker = children[0]
            if worker.memory_info().rss >= 80 * 1024**2:
                return worker
        await asyncio.sleep(0.02)
    raise RuntimeError("No worker observed")


async def exercise(home):
    versions = []
    tokens = []
    files = []
    for i, scope in enumerate(SCOPES):
        with patch.dict(os.environ, **scope):
            versions.append(fingerprint())
        path = home / f"file-{i}.txt"
        lines = [
            f"{MARKERS[i]} {j} "
            + ("navigation lighthouse " * 5 if j == 9 else "forest reserve " * 5)
            + "The field notebook describes a shelter and the coast. " * 12
            for j in range(20)
        ]
        path.write_text("\n".join(lines))
        files.append(path)
        tokens.append(issue(path, scope))
    replace = issue(files[0], SCOPES[0])
    private = [str(home), *tokens, replace]
    invalid = 0
    recoveries = 0
    async with (
        connect(SCOPES[0], [*private, MARKERS[1]]) as left,
        connect(SCOPES[1], [*private, MARKERS[0]]) as right,
    ):
        for i, session in enumerate((left, right)):
            for tool in ("preview", "analyze"):
                denied(
                    await session.tool(tool, request=job(tokens[1 - i])),
                    "invalid_reference",
                )
                invalid += 1
            plan = await session.tool("preview", request=job(tokens[i]))
            require(
                plan["status"] == "preview"
                and not plan["execution"]["steps"]
                and plan["planning"]["context"]["limit"] == 3,
                "Preview",
            )
        fragments = check(await left.tool("analyze", request=job(tokens[0])), 0)
        check(await right.tool("analyze", request=job(tokens[1])), 1)
        worker = await active(left, job(tokens[0]))
        denied(await right.tool("analyze", request=job(tokens[1])), "busy")
        since = time.monotonic()
        await left.send(
            "notifications/cancelled",
            {"requestId": left.seq, "reason": "Local isolation trial"},
            True,
        )
        ans = await left.receive()
        require(
            "error" in ans and "result" not in ans, "Unexpected cancellation response"
        )
        while worker.is_running() and time.monotonic() - since < 10:
            await asyncio.sleep(0.02)
        require(not worker.is_running(), "Worker survived cancellation")
        stopped = time.monotonic() - since
        for _ in range(100):
            out = await right.tool("analyze", request=job(tokens[1]))
            if out["status"] == "ok":
                break
            denied(out, "busy")
            await asyncio.sleep(0.02)
        check(out, 1)
        recoveries += 1
        left.private.append(MARKERS[0])
        worker = await active(left, job(tokens[0]))
        withdraw(tokens[0], SCOPES[0])
        failure = (await left.receive())["result"]["structuredContent"]
        denied(failure, "invalid_reference")
        require(
            failure["failure_trace"]["worker_attempts"] == 1
            and not worker.is_running(),
            "Late revocation",
        )
        denied(await left.tool("preview", request=job(tokens[0])), "invalid_reference")
        left.private.remove(MARKERS[0])
        require(
            check(await left.tool("analyze", request=job(replace)), 0) == fragments,
            "Replacement grant",
        )
        recoveries += 1
        check(await right.tool("analyze", request=job(tokens[1])), 1)
    withdraw(replace, SCOPES[0])
    withdraw(tokens[1], SCOPES[1])
    return {
        "engines": versions,
        "cross_denied": invalid,
        "cancel_exit_seconds": stopped,
        "busy_observed": True,
        "revoked_active": True,
        "revoked_preview": True,
        "recovered": recoveries,
        "split_passages": 20,
        "fragments": fragments,
        "checked_contexts": 5,
        "opposite_marker_disclosures": 0,
    }


async def run():
    verify()
    isolation = network()
    with (
        research() as models,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(models.parent)),
    ):
        require(
            verify_artifacts("paraphrase-minilm")["revision"]
            == PINS["paraphrase-minilm"],
            "Revision",
        )
        receipt = await exercise(models.parent)
        require(network() == isolation, "Isolation changed")
    return {
        "protocol": LOCK,
        "stdio": VERSION,
        "adapter": digest(Path(__file__)),
        "policy": POLICY,
        "helpers": {
            k: digest(HERE / k)
            for k in ("isolation_probe.py", "mmlong_rank.py", "retrieval_diagnostic.py")
        },
        "isolation": isolation,
        "model": PINS["paraphrase-minilm"],
        "results": receipt,
        "scope": "Two local launchers and one shared store. Synthetic markers on stdout. One pooled encoder vs embedding forbidden. Cancel and revoke after observing child RSS of 80 MiB. No cross-host or malicious-user claim.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
