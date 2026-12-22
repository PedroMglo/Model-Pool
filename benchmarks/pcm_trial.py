"""Paired PT and EN header requests for each private recording, with a second consumer."""

import asyncio
import base64
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import coraa
from audio_info import POLICY, PROMPTS, probe
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import connect
from pcm_reference import reference

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "pcm-audit"
PLAN = HERE / "pcm-queue-plan.json"
SIZES = {"pt-PT": 604, "en-US": 563, "coraa": 326}
WHEEL = BASE / "workeruid/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
READER = BASE / "Q05/reader/bin/python"
LIMIT = 1200


def read(path):
    return json.loads(path.read_bytes())


def audio(locale):
    if locale == "coraa":
        with ZipFile(coraa.ZIP) as archive:
            require(
                len(archive.namelist()) == len(set(archive.namelist())),
                "Repeated member",
            )
            for _, (name, _) in sorted(coraa.index().items()):
                require(
                    0 < archive.getinfo(name).file_size <= 16 * 1024**2, "Member size"
                )
                yield archive.read(name)
    else:
        with subprocess.Popen(
            [READER, "-IB", HERE / "pcm_reader.py", locale], stdout=subprocess.PIPE
        ) as proc:
            for line in proc.stdout:
                yield base64.b64decode(line.strip(), validate=True)
            require(proc.wait() == 0, "Audio reader")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory():
    verify()
    files = read(HERE / "minds-vectors-plan.json")["files"]
    require(
        all(digest(BASE / "minds/in" / k) == v for k, v in files.items()),
        "MInDS sources",
    )
    with coraa.ZIP.open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == coraa.SHA,
            "CORAA test archive",
        )
    rows = {}
    seen = set()
    for locale, n in SIZES.items():
        rows[locale] = [(sha(raw), reference(raw)) for raw in audio(locale)]
        seen.update(h for h, _ in rows[locale])
        require(len(rows[locale]) == n, "Incomplete population")
    require(len(seen) == sum(SIZES.values()), "Repeated audio")
    return rows


def plan(rows):
    require(os.getenv("MODEL_POOL_QUEUE_MS") == "5000", "Admission queue")
    wheel = read(HERE / "results/delivery-workeruid.json")["archive"]
    require(check_install(WHEEL, wheel) == 56, "Candidate")
    require(
        os.getenv("MODEL_POOL_CONSUMER") == "pcm-inspection"
        and not (Path(os.environ["MODEL_POOL_HOME"]) / "models").exists(),
        "Admission",
    )
    return {
        "protocol": LOCK,
        "queue_ms": 5000,
        "initial_plan": digest(HERE / "pcm-plan.json"),
        "exclude_prefix": 8,
        "evaluation": "The prior fail-fast run stopped on CLI parity during contention. Retain all calls for operation metrics. Exclude the first eight clips of each partition from quality qualification, including every clip reached by the original run. No retry per call under queued admission. Group both MInDS locales together as one origin. Track complete correctness including display in each request language separately.",
        "wheel": wheel,
        "engine": fingerprint(),
        "sizes": SIZES,
        "datasets": {
            "minds": seal(read(HERE / "minds-vectors-plan.json")["files"]),
            "coraa": seal([coraa.SHA, coraa.LIST]),
        },
        "inputs": {k: seal([h for h, _ in v]) for k, v in rows.items()},
        "reference": {k: seal([x for _, x in v]) for k, v in rows.items()},
        "helpers": {
            n: digest(HERE / n)
            for n in (
                "pcm_reader.py",
                "pcm_reference.py",
                "pcm_trial.py",
                "coraa.py",
                "audio_info.py",
                "check.py",
                "isolation_probe.py",
                "context_migration.py",
                "disconnected_trial.py",
                "observation/sitecustomize.py",
                "faquad_score.py",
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
        "policy": POLICY,
        "prompts": PROMPTS,
        "seconds": LIMIT,
        "target": "All 1493 distinct mono WAV clips. Use the same three fixed prompt pairs in sequence per source. Alternate first language. Verify preview, provider and provenance, codec, sample rate, channels, duration within one microsecond, localized stream fields. No inference or refresh. Refusals count as misses. No retry or tuning.",
        "controls": "One session per partition, concurrent under one consumer. A second consumer must fail before each measurement. Revoke and check every grant. First and last of each partition also have CLI parity and exclusion checks. Wall clock and peak process tree per ask.",
        "scope": "Two sources. PT and EN denote the request language. Both MInDS partitions form one origin. Sources used earlier for other tasks. Header structure inspected before registration. No transcription, voice quality, speaker independence or deployment claim.",
    }


async def lane(locale, client, other, folder, expected):
    with (folder / (locale + ".jsonl")).open("x") as out:
        for i, raw in enumerate(audio(locale)):
            require(sha(raw) == expected[i][0], "Unexpected input")
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                path = Path(temp) / "clip.wav"
                path.write_bytes(raw)
                token = grant(path)["file_ref"]
                try:
                    denied = await other.tool(
                        "analyze",
                        request={
                            "file_ref": token,
                            "capabilities": ["media_info"],
                            "inputs": {},
                            "policy": POLICY,
                        },
                    )
                    require(
                        denied["status"] == "error"
                        and denied["error"]["code"] == "invalid_reference"
                        and not denied.get("result")
                        and not denied["execution"]["steps_used"]
                        and token not in json.dumps(denied),
                        "Cross-consumer access",
                    )
                finally:
                    revoke(token)
                data = await probe(client, path, i, i in (0, len(expected) - 1), False)
                print(
                    json.dumps({"index": i, "hash": sha(raw), "data": data}),
                    file=out,
                    flush=True,
                )
        require(i + 1 == len(expected), "Missing clips")


async def run(folder, rows, pin):
    from contextlib import AsyncExitStack

    start = time.monotonic()
    settings = {
        "MODEL_POOL_TEST_EVENTS": str(folder / "events"),
        "PYTHONPATH": str(HERE / "observation"),
    }
    private = [str(HERE.parent), "clip.wav"]
    async with AsyncExitStack() as stack:
        tasks = []
        for locale in rows:
            own = await stack.enter_async_context(connect(settings, private))
            other = await stack.enter_async_context(
                connect({**settings, "MODEL_POOL_CONSUMER": "pcm-unrelated"}, private)
            )
            tasks.append((locale, own, other, folder, rows[locale]))
        await asyncio.gather(*(lane(*args) for args in tasks))
    elapsed = time.monotonic() - start
    counts = Counter((folder / "events").read_text().splitlines())
    require(
        set(counts) == {"started", "worker", "server"}
        and counts["server"] == 6
        and counts["started"] == 6 + counts["worker"]
        and elapsed <= LIMIT,
        "Budget or event audit",
    )
    require(network() and pin == plan(inventory()) == read(PLAN), "Study drift")
    result = {
        "seconds": elapsed,
        "events": counts,
        "plan": digest(PLAN),
        "records": {k: digest(folder / (k + ".jsonl")) for k in rows},
    }
    with (folder / "seal.json").open("x") as out:
        print(json.dumps(result, sort_keys=True), file=out)
    print(elapsed, counts)


if __name__ == "__main__":
    os.umask(0o077)
    network()
    with (WORK / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = inventory()
        pin = plan(rows)
        if sys.argv[1:] == ["--plan"]:
            with PLAN.open("x") as out:
                print(json.dumps(pin, indent=2, sort_keys=True), file=out)
            print(digest(PLAN))
        else:
            (name,) = sys.argv[1:]
            require(name.isalnum() and read(PLAN) == pin, "Plan or output")
            folder = WORK / name
            folder.mkdir(mode=0o700)
            asyncio.run(run(folder, rows, pin))
