"""Preregister and seal paired critical-rate questions on two public catalogues."""

import asyncio
import fcntl
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "registry-rate"
PLAN = HERE / "registry-rate-plan.json"
WHEEL = BASE / "rateproof/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
SOURCES = {
    "pci-ids": Path("/usr/share/hwdata/pci.ids"),
    "iso-codes": Path("/usr/share/iso-codes/json/iso_639-3.json"),
}
COUNT = 192
POLICY = {
    "risk": "critical",
    "max_steps": 2,
    "max_mib": 1024,
    "max_seconds": 20,
    "max_threads": 1,
    "include_intermediate": True,
}
PROMPTS = {
    "pt": [
        "Estima a taxa posterior de ocorrências.",
        "Qual é a distribuição posterior da taxa de sucesso?",
        "Estimativa bayesiana da probabilidade de ocorrência.",
        "Faz uma análise bayesiana destes eventos.",
    ],
    "en": [
        "Estimate the posterior rate of occurrences.",
        "What is the posterior distribution of the success rate?",
        "Bayesian estimate of the probability of occurrence.",
        "Run a Bayesian analysis on these events.",
    ],
}


def read(path):
    return json.loads(path.read_bytes())


def extract(source):
    if source == "iso-codes":
        rows = read(SOURCES[source])["639-3"]
        items = {r["alpha_3"]: int(r["type"] == "L") for r in rows}
        require(len(items) == len(rows) == 7923, "Language coverage")
    else:
        items = {}
        vendor = device = None
        for line in SOURCES[source].read_text().splitlines():
            if line.startswith("C "):
                break
            if not line or line.startswith("#"):
                continue
            row = re.match(r"^(\t{0,2})([0-9a-f]{4}) ", line)
            require(row, "Device syntax")
            level, key = row.groups()
            if not level:
                vendor, device = key, None
            elif len(level) == 1:
                device = vendor + ":" + key
                require(device not in items, "Duplicate device")
                items[device] = 0
            else:
                require(device is not None, "Orphan subsystem")
                items[device] = 1
        require(len(items) == 21930, "Device coverage")
    return sorted(items.items(), key=lambda row: seal([source, row[0]]))


def inventory():
    return {
        src: [rows[i::COUNT] for i in range(COUNT)]
        for src in SOURCES
        for rows in [extract(src)]
    }


def plan(cases):
    verify()
    wheel = read(HERE / "results/delivery-rateproof.json")["archive"]
    require(check_install(WHEEL, wheel) == 56, "Installation")
    return {
        "protocol": LOCK,
        "wheel": wheel,
        "engine": fingerprint(),
        "network": network(),
        "hardware": seal(
            [
                next(
                    line
                    for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "sources": {k: digest(f) for k, f in SOURCES.items()},
        "groups": {k: seal(v) for k, v in cases.items()},
        "distinct_vectors": {
            k: len({seal([x for _, x in group]) for group in v})
            for k, v in cases.items()
        },
        "files": {
            f: digest(HERE / f)
            for f in (
                "registry_trial.py",
                "registry_reference.py",
                "context_migration.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
            )
        },
        "policy": POLICY,
        "prompts": PROMPTS,
        "groups_per_source": COUNT,
        "limit_seconds": 1200,
        "population": "PCI ID Project devices with at least one subsystem, and ISO 639-3 entries marked L. Sort by hash of source and ID, deal all rows into 192 disjoint groups per source. Only flags sent to MCP. No inference about the population or the validity of iid assumptions.",
        "evaluation": "Two isolated local stores in parallel, one process per source. Ask preview and critical execution, PT and EN alternating first language, four prompts rotating per language. No retries. Score every eligible group. Check plan, operation, provenance, both evidence items, recomputed counts, ratio, exact bounds via negative binomial expansion, localized answer and user-visible numbers. Count refusals as misses. Audit subprocess and network events. Cost covers both calls per case. Independent data by source, paired instructions are not independent samples. No promotion.",
    }


async def lane(src, groups, folder):
    home = folder / src
    home.mkdir(mode=0o700)
    env = {
        "MODEL_POOL_HOME": str(home),
        "MODEL_POOL_CONSUMER": "rate-" + src,
        "MODEL_POOL_TEST_EVENTS": str(home / "events"),
        "PYTHONPATH": str(HERE / "observation"),
    }
    private = [str(HERE.parent), str(SOURCES[src]), env["MODEL_POOL_CONSUMER"]]
    async with connect(env, private) as client:
        with (folder / (src + ".jsonl")).open("x") as out:
            for i, group in enumerate(groups):
                values = [x for _, x in group]
                for lang in ("pt", "en") if i % 2 == 0 else ("en", "pt"):
                    args = {
                        "instruction": PROMPTS[lang][i % 4],
                        "inputs": {"values": values},
                        "presentation": "diagnostic",
                        "policy": POLICY,
                    }
                    start = time.monotonic()
                    preview = await client.tool("ask", preview=True, **args)
                    answer = await client.tool("ask", **args)
                    elapsed = time.monotonic() - start
                    print(
                        json.dumps(
                            {
                                "index": i,
                                "lang": lang,
                                "request": seal(args),
                                "seconds": elapsed,
                                "preview": preview,
                                "answer": answer,
                            },
                            allow_nan=False,
                        ),
                        file=out,
                        flush=True,
                    )
    return dict(Counter((home / "events").read_text().splitlines()))


async def run(cases, pin, folder):
    require(pin == read(PLAN), "Preregistration")
    folder.mkdir(mode=0o700)
    start = time.monotonic()
    events = await asyncio.gather(*(lane(src, v, folder) for src, v in cases.items()))
    elapsed = time.monotonic() - start
    require(
        elapsed <= pin["limit_seconds"] and plan(inventory()) == pin, "Time or drift"
    )
    result = {
        "plan": digest(PLAN),
        "wall_seconds": elapsed,
        "events": dict(zip(cases, events, strict=True)),
        "records": {src: digest(folder / (src + ".jsonl")) for src in cases},
    }
    with (folder / "seal.json").open("x") as f:
        print(json.dumps(result, sort_keys=True), file=f)
    print(elapsed, events)


if __name__ == "__main__":
    os.umask(0o077)
    with (WORK / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cases = inventory()
        pin = plan(cases)
        if sys.argv[1:] == ["pin"]:
            with PLAN.open("x") as f:
                print(json.dumps(pin, indent=2), file=f)
        else:
            require(
                len(sys.argv) == 2 and re.fullmatch(r"run-[0-9]+", sys.argv[1]),
                "New run name",
            )
            asyncio.run(run(cases, pin, WORK / sys.argv[1]))
