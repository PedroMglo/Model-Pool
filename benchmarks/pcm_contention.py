"""Paired admission measurements using only the 24 excluded recordings."""

import asyncio
import fcntl
import json
import math
import os
import sys
import tempfile
import time
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from statistics import median
from unittest.mock import patch

from audio_info import extract
from check import HERE, digest, require
from isolation_probe import connect
from pcm_reference import grade
from pcm_trial import (
    PLAN,
    POLICY,
    PROMPTS,
    SIZES,
    WORK,
    audio,
    grant,
    inventory,
    network,
    plan,
    read,
    revoke,
    sha,
)

from model_pool_mcp.qualification import seal

DESIGN = HERE / "pcm-contention-plan.json"
ARMS = {
    "immediate": (0, 0),
    "serial": (0, 0),
    "wait": (1000, 0),
    "ordered": (0, 1000),
    "long": (0, 5000),
}
CLIENTS = ["pcm-one", "pcm-two", "pcm-three"]
LANGUAGES = ("pt", "en")


def design(rows):
    require(plan(rows) == read(PLAN), "Base plan")
    return {
        "base": digest(PLAN),
        "adapter": digest(HERE / "pcm_contention.py"),
        "arms": {name: list(a) for name, a in ARMS.items()},
        "clips": seal({k: [h for h, _ in v[:8]] for k, v in rows.items()}),
        "scope": "Two rounds in opposite arm order. Same 24 excluded recordings and two prompt languages per arm. Three distinct consumers. Each burst offers three files at once, one per consumer, rotating source order. Serial dispatch includes client waiting in time to answer. Same 20s deadline from burst arrival. No retries. Verify correctness and refusal, total time, latency and additional recoveries against immediate admission. No qualification or promotion.",
    }


def release(consumer, token):
    with patch.dict(os.environ, MODEL_POOL_CONSUMER=consumer):
        revoke(token)


async def issue(client, token, truth, i, lang, start):
    args = {
        "instruction": PROMPTS[lang][i % 3],
        "presentation": "diagnostic",
        "policy": POLICY,
        "file_ref": token,
    }
    out = await client.tool("ask", **args)
    elapsed = time.monotonic() - start
    require(
        elapsed <= POLICY["max_seconds"] and token not in json.dumps(out),
        "Deadline or leak",
    )
    answer = extract(
        out, lang, ["metadata"] if i % 3 == 1 else ["duration", "metadata"]
    )
    if "error" in answer:
        require(
            answer["error"] == "busy"
            and not out["execution"]["steps_used"]
            and not out.get("evidence"),
            "Unexpected failure",
        )
        status = "busy"
    else:
        status = grade({"answer": answer, "display": out["answer"]}, truth, lang)
    return [status, elapsed]


async def series(arm, rd, files, rows, folder):
    wait, queue = ARMS[arm]
    events = folder / (arm + str(rd) + ".events")
    async with AsyncExitStack() as stack:
        sessions = []
        for c in CLIENTS:
            env = {
                "MODEL_POOL_CONSUMER": c,
                "MODEL_POOL_QUEUE_MS": str(queue),
                "MODEL_POOL_WAIT_MS": str(wait),
                "MODEL_POOL_TEST_EVENTS": str(events),
                "PYTHONPATH": str(HERE / "observation"),
            }
            client = await stack.enter_async_context(
                connect(env, [str(HERE.parent), "clip.wav"])
            )
            info = await client.tool("capabilities")
            require(
                info["admission"]["queue_ms"] == queue
                and info["admission"]["wait_ms"] == wait,
                "Admission",
            )
            sessions.append(client)
        results = []
        for i in range(8):
            for lang in LANGUAGES[:: (-1 if rd else 1)]:
                with (
                    tempfile.TemporaryDirectory(dir=folder) as temp,
                    patch.dict(os.environ),
                ):
                    args = []
                    try:
                        for j, c in enumerate(CLIENTS):
                            loc = list(SIZES)[(i + j + rd) % 3]
                            os.environ["MODEL_POOL_CONSUMER"] = c
                            directory = Path(temp) / str(j)
                            directory.mkdir()
                            path = directory / "clip.wav"
                            path.write_bytes(files[loc][i])
                            token = grant(path)["file_ref"]
                            args.append((sessions[j], token, rows[loc][i][1], i, lang))
                        start = time.monotonic()
                        if arm == "serial":
                            burst = [await issue(*req, start) for req in args]
                        else:
                            burst = await asyncio.gather(
                                *(issue(*req, start) for req in args)
                            )
                        results.append(burst)
                    finally:
                        for c, req in zip(CLIENTS, args):
                            release(c, req[1])
    accepted = sum(row[0] != "busy" for burst in results for row in burst)
    require(
        Counter(events.read_text().splitlines())
        == {"started": 3 + accepted, "server": 3, "worker": accepted},
        "Observed work",
    )
    return results


def summary(trials):
    report = {}
    for arm in ARMS:
        bursts = [group for rd in trials for group in rd[arm]]
        answers = [r for b in bursts for r in b]
        before = [r for rd in trials for b in rd["immediate"] for r in b]
        require(len(bursts) == 32 and all(len(b) == 3 for b in bursts), "Population")
        ok = [r[0] == "correct" for r in answers]
        latency = sorted(t * 1000 for s, t in answers if s == "correct")
        wall = sum(max(t for s, t in b) for b in bursts)
        report[arm] = {
            "statuses": dict(Counter(s for s, t in answers)),
            "correct_by_consumer": [sum(ok[j::3]) for j in range(3)],
            "correct_by_round": [sum(ok[:48]), sum(ok[48:])],
            "recovered": sum(
                valid and r[0] != "correct" for valid, r in zip(ok, before, strict=True)
            ),
            "lost": sum(
                not valid and r[0] == "correct"
                for valid, r in zip(ok, before, strict=True)
            ),
            "bursts_seconds": wall,
            "correct_p50_ms": median(latency) if latency else None,
            "correct_p95_ms": latency[math.ceil(0.95 * len(latency)) - 1]
            if latency
            else None,
            "ms_per_correct": 1000 * wall / sum(ok) if any(ok) else None,
        }
    return report


async def run(folder, rows):
    files = {k: [raw for i, raw in enumerate(audio(k)) if i < 8] for k in SIZES}
    require(
        all(
            [sha(raw) for raw in files[k]] == [h for h, _ in rows[k][:8]] for k in files
        ),
        "Reused clips",
    )
    trials = []
    for rd in range(2):
        order = list(ARMS)[:: (-1 if rd else 1)]
        trials.append(
            {name: await series(name, rd, files, rows, folder) for name in order}
        )
    with (folder / "bursts.json").open("x") as out:
        print(json.dumps(trials), file=out)
    return trials


if __name__ == "__main__":
    os.umask(0o077)
    network()
    with (WORK / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = inventory()
        if sys.argv[1:] == ["--plan"]:
            with DESIGN.open("x") as out:
                print(json.dumps(design(rows), sort_keys=True, indent=2), file=out)
        else:
            require(read(DESIGN) == design(rows), "Design changed")
            name = sys.argv[1]
            require(name.isalnum(), "Folder")
            folder = WORK / name
            if sys.argv[2:] == ["--replay"]:
                trials = read(folder / "bursts.json")
            else:
                folder.mkdir(mode=0o700)
                trials = asyncio.run(run(folder, rows))
            network()
            print(
                json.dumps(
                    {
                        "design": digest(DESIGN),
                        "measurements": seal(trials),
                        "promotion": False,
                        "arms": summary(trials),
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
