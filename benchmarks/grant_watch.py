"""Paired offline revocation probe with two scoped consumers and shared weights."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import audited_pairs as observer
import bitext
from check import HERE, LOCK, digest, require, verify
from context_isolation import active, denied, issue, withdraw
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import connect, request

from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
MARKS = ("cobalt_harbour_703", "amber_summit_408")
POLICIES = [
    {
        "MODEL_POOL_CONSUMER": "audit-first" if i == 0 else "audit-second",
        "MODEL_POOL_EXCLUDE_MODELS": excluded,
        "MODEL_POOL_NATIVE_SLOT": "1",
        "MODEL_POOL_WAIT_MS": "0",
        "MODEL_POOL_QUEUE_MS": "0",
        "MODEL_POOL_QUEUE_PER_CONSUMER": "0",
    }
    for i, excluded in enumerate(bitext.ENCODERS)
]


def job(refs):
    return {
        "file_refs": list(refs),
        "capabilities": ["align"],
        "inputs": {"alignment_unit": "line"},
        "allow_partial": True,
        "policy": {**bitext.POLICY, "include_intermediate": True},
    }


def workers(log):
    return log.read_text().splitlines().count("worker")


def blocked(out):
    denied(out, "invalid_reference")
    require(
        out["failure_trace"]["worker_errors"] == []
        and not out.get("result_evidence")
        and "vectors" not in json.dumps(out),
        "Rejected evidence",
    )


async def foreign(session, own, other):
    for index in (0, 1):
        refs = list(own)
        refs[index] = other[index]
        for tool in ("preview", "analyze"):
            output = await session.tool(tool, request=job(refs))
            blocked(output)
            require(
                output["execution"]["steps_used"]
                == output["failure_trace"]["worker_attempts"]
                == 0,
                "Work on foreign references",
            )


async def interrupt(sessions, paths, refs, logs, owner, index, expected):
    session, peer = sessions[owner], sessions[1 - owner]
    start = workers(logs[owner])
    session.private.append(MARKS[owner])
    worker = await active(session, job(refs[owner]))
    count = await peer.tool("analyze", request=request(refs[1 - owner][0]))
    require(
        count["status"] == "ok"
        and count["result"]["words"] == 30
        and count["execution"]["models_loaded"]
        == count["execution"]["generative_calls"]
        == 0
        and count["result_evidence"]["count"],
        "Peer count",
    )
    busy = await peer.tool("analyze", request=job(refs[1 - owner]))
    denied(busy, "busy")
    require(
        not busy["failure_trace"]["charged_steps"]
        and worker.is_running()
        and workers(logs[owner]) == start + 1,
        "Missed revocation window",
    )
    withdraw(refs[owner][index], POLICIES[owner])
    tick = time.monotonic()
    response = (await session.receive())["result"]
    elapsed = time.monotonic() - tick
    require(
        not response["isError"] and not worker.is_running(),
        "Orphan or transport failure",
    )
    out = response["structuredContent"]
    blocked(out)
    trace = out["failure_trace"]
    require(
        trace["worker_attempts"] == workers(logs[owner]) - start == expected
        and trace["charged_steps"] == ["align"] + ["embed"] * expected,
        "Unexpected dispatch",
    )
    for tool in ("preview", "analyze"):
        denied_again = await session.tool(tool, request=job(refs[owner]))
        blocked(denied_again)
        require(denied_again["execution"]["steps_used"] == 0, "Reused revoked grant")
    replacement = issue(paths[owner][index], POLICIES[owner])
    refs[owner][index] = replacement
    for client in sessions:
        client.private.append(replacement)
    session.private.remove(MARKS[owner])
    return {
        "owner": owner,
        "revoked_index": index,
        "workers": expected,
        "phase": trace["phase"],
        "return_ms": round(elapsed * 1000, 3),
    }


async def restored(session, refs, owner):
    name = bitext.ENCODERS[1 - owner]
    out = await session.tool("analyze", request=job(refs))
    require(
        out["status"] == "ok"
        and out["execution"]["models_loaded"] == 2
        and out["execution"]["steps_used"] == 3
        and not out["execution"]["generative_calls"],
        "Recovery",
    )
    hits = out["result"]["alignments"]
    require(
        len(hits) == 10
        and all(
            h["source"]["line"] + h["target"]["line"] == 11
            and MARKS[owner] in h["target"]["text"]
            for h in hits
        ),
        "Alignment",
    )
    providers = [
        o["provenance"] for o in out["operations"] if o["capability"] == "embed"
    ]
    require(
        len(providers) == 2
        and all(
            p["model"] == name and p["revision"] == bitext.PINS[name] for p in providers
        )
        and out["result_evidence"]["align"],
        "Crossed policy",
    )
    return name


async def exercise(home, folder, expected):
    logs = [folder / f"{i}.events" for i in range(2)]
    env = [
        p | {"PYTHONPATH": str(observer.OBS), "MODEL_POOL_TEST_EVENTS": str(logs[i])}
        for i, p in enumerate(POLICIES)
    ]
    paths = [[home / f"scope_probe_{i}_{k}.txt" for k in (0, 1)] for i in (0, 1)]
    refs = [[], []]
    texts = []
    stderr = folder / "stderr"
    launch = asyncio.create_subprocess_exec
    cases = []
    try:
        for i, group in enumerate(paths):
            lines = [
                f"{MARKS[i]} {word} {j}"
                for j, word in enumerate(
                    (
                        "river",
                        "hair",
                        "tunnel",
                        "whistle",
                        "flower",
                        "football",
                        "potato",
                        "mug",
                        "train",
                        "hospital",
                    )
                )
            ]
            texts.append(lines)
            for k, path in enumerate(group):
                path.write_text("\n".join(lines if not k else lines[::-1]))
                refs[i].append(issue(path, POLICIES[i]))
        forbidden = [str(home), str(Path.cwd()), "scope_probe_", *refs[0], *refs[1]]
        with stderr.open("xb") as err:

            async def redirect(*args, **kwargs):
                return await launch(*args, **kwargs, stderr=err)

            with patch.object(asyncio, "create_subprocess_exec", redirect):
                async with (
                    connect(env[0], [*forbidden, MARKS[1]]) as first,
                    connect(env[1], [*forbidden, MARKS[0]]) as second,
                ):
                    sessions = (first, second)
                    for i in (0, 1):
                        await foreign(sessions[i], refs[i], refs[1 - i])
                    for index in (1, 0):
                        for owner in (0, 1):
                            cases.append(
                                await interrupt(
                                    sessions, paths, refs, logs, owner, index, expected
                                )
                            )
                            print(
                                owner,
                                index,
                                cases[-1]["return_ms"],
                                file=sys.stderr,
                                flush=True,
                            )
                    recovered = [
                        await restored(sessions[i], refs[i], i) for i in (0, 1)
                    ]
                require(
                    first.process.returncode == second.process.returncode == 0,
                    "Server shutdown",
                )
        observer.private_check(stderr.read_text(), [*first.private, *second.private])
        return {
            "inputs": seal(texts),
            "events": [observer.events(log, 1, 0, 2 * expected + 2) for log in logs],
            "revocations": cases,
            "restored": recovered,
            "foreign_denied": 8,
            "revoked_denied": 8,
            "peer_native": 4,
            "peer_busy": 4,
        }
    finally:
        for i, group in enumerate(refs):
            for token in group:
                withdraw(token, POLICIES[i])


def main(version):
    verify()
    isolated = network()
    require(version in ("alignguard", "grantwatch"), "Version")
    wheel = BASE / version / "1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
    check_install(wheel, digest(wheel))
    folder = Path(os.environ["TMPDIR"])
    with (
        bitext.store(bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        for k in bitext.ENCODERS:
            item = bitext.verify_artifacts(k)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[k], "Weights"
            )
        data = asyncio.run(exercise(home, folder, 2 if version == "alignguard" else 1))
    require(network() == isolated, "Network change")
    return data | {
        "wheel": digest(wheel),
        "protocol": LOCK,
        "network": isolated,
        "settings": POLICIES,
        "policy": job([])["policy"],
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "grant_watch.py",
                "context_isolation.py",
                "context_migration.py",
                "bitext.py",
                "audited_pairs.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "disconnected_trial.py",
            )
        },
        "scope": "Two local stdio processes, trusted launcher, synthetic TXT inputs and real CPU weights. Return time is measured from withdrawal to the RPC response. No same-user OS isolation claim.",
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), sort_keys=True, indent=2))
