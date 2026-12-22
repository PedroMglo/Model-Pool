"""Audit text migration via MCP with actual IANA tables and independent patch replay."""

import asyncio
import json
import os
import re
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from wheel_inventory import command, peak, refusal

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

WORK = HERE.parent / "artifacts/benchmarks/v1/lineproof"
PLAN = HERE / "zone-review-plan.json"
SOURCES = ("zone.tab", "zone1970.tab")
VERSIONS = ("runtimecheck", "lineproof")
PROMPTS = {
    "count": [
        "Conta as linhas, palavras e caracteres",
        "Count the lines, words and characters",
    ],
    "literal": ['Procura literalmente "{}"', 'Find the literal "{}"'],
    "compare": ["Compara os ficheiros", "Compare the files"],
}
ARMS = ("analyze", "pt", "en")
POLICY = {"max_steps": 2, "max_mib": 1024, "max_seconds": 20, "max_threads": 1}


def cases():
    sources = [(WORK / "inputs" / k).read_text() for k in SOURCES]
    rows = [
        [s for s in src.splitlines() if s and not s.startswith("#")] for src in sources
    ]

    def area(row):
        return row.split("\t")[2].split("/")[0]

    areas = sorted({area(row) for group in rows for row in group})
    require(
        len(areas) == 10 and all("public domain" in s for s in sources), "Population"
    )
    yield "whole", *sources, "Europe/Lisbon"
    for region in areas:
        pair = [
            "# "
            + region
            + "\n"
            + "".join(row + "\n" for row in group if area(row) == region)
            for group in rows
        ]
        yield region, *pair, region + "/"


def wheel(key):
    return WORK.parent / ("rebuilt-" + key) / "model_pool_mcp-0.5.1-py3-none-any.whl"


def pin():
    verify()
    return {
        "protocol": LOCK,
        "helpers": {
            k: digest(HERE / k)
            for k in [
                "zone_review.py",
                "check.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
            ]
        },
        "wheels": {k: digest(wheel(k)) for k in VERSIONS},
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
        "source": "tzdata-2026f-1.fc44.noarch, /usr/share/zoneinfo, public domain as stated in both headers",
        "files": {k: digest(WORK / "inputs" / k) for k in SOURCES},
        "cases": {r[0]: seal(r) for r in cases()},
        "prompts": PROMPTS,
        "policy": POLICY,
        "case_seconds": 120,
        "scope": "One English dataset. Whole files and ten overlapping regional exports including an empty region with header. Each primary job uses original LF endings. Count and case-sensitive lookup on the new table, compare legacy with current. Exact output per request. Rebuild both line sequences from the edits. No minimum edit distance claim.",
        "controls": "Newline-only change to the new table versus itself is a diagnostic after observing the defect on artificial inputs. Same wheel budget, corpus, explicit selections and automatic PT/EN. Require full trace, CLI agreement, exclusion and reference isolation. No model calls, no promotion. Count each contract separately. Do not treat repeated routes or subsets as independent origins.",
    }


def check_patch(before, after, result):
    # Use the known LF format, then verify every coordinate and intervening span.
    def lines(text):
        return text.removesuffix("\n").split("\n")

    left, right = lines(before), lines(after)
    if result["truncated"] or result["count"] != len(result["changes"]):
        return False
    a = b = 0
    for edit in result["changes"]:
        old, new = edit["before"], edit["after"]
        i, j = old["line"] - 1, new["line"] - 1
        x, y = old["lines"], new["lines"]
        if not (
            a <= i <= len(left) and b <= j <= len(right) and left[a:i] == right[b:j]
        ):
            return False
        if x == y or edit["kind"] != (
            "replace" if x and y else "delete" if x else "insert"
        ):
            return False
        a, b = i + len(x), j + len(y)
        if left[i:a] != x or right[j:b] != y:
            return False
    return left[a:] == right[b:]


def correct(job, result, left, right, query):
    if job == "count":
        return result == {
            "lines": right.count("\n"),
            "words": len(re.findall(r"\S+", right)),
            "characters": len(right),
        }
    if job == "literal":
        expected = []
        for i, row in enumerate(right.split("\n"), 1):
            for m in re.finditer(re.escape(query), row):
                expected.append(
                    {
                        "page": None,
                        "line": i,
                        "column": m.start() + 1,
                        "excerpt": row[max(0, m.start() - 60) : m.start() + 120],
                    }
                )
        return result == {
            "matches": expected,
            "count": len(expected),
            "truncated": False,
            "case_sensitive": True,
        }
    if job == "ending":
        return (
            check_patch(right, right.removesuffix("\n"), result)
            and result["count"] == 0
        )
    return check_patch(left, right, result)


def validate(out, cap):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["steps"] == [cap]
        and ex["steps_used"] == 1
        and ex["models_loaded"] == ex["generative_calls"] == 0,
        "Execution",
    )
    evidence = out["evidence"]
    sources = evidence[:-1]
    require(
        [e["capability"] for e in sources] == ["text"] * (2 if cap == "compare" else 1)
        and [e["source"] for e in sources] == list(range(len(sources)))
        and evidence[-1]["capability"] == cap
        and evidence[-1]["depends_on"] == [e["id"] for e in sources]
        and out["result_evidence"][cap] == [e["id"] for e in evidence],
        "Provenance",
    )
    return out["result"]


async def review(main, peer, work, private, case, offset):
    name, left, right, query = case
    tick = time.monotonic()
    refs = []
    output = {}
    try:
        for i, body in enumerate((left, right, right.removesuffix("\n"))):
            f = work / f"private-{offset}-{i}.txt"
            f.write_text(body)
            ref = grant(f, ttl=180)["file_ref"]
            private.extend([ref, f.name])
            refs.append(ref)
        for job in (*PROMPTS, "ending"):
            cap = "compare" if job == "ending" else job
            files = (
                {"file_refs": refs[1:] if job == "ending" else refs[:2]}
                if cap == "compare"
                else {"file_ref": refs[1]}
            )
            req = dict(
                files,
                capabilities=[cap],
                inputs={"query": query} if cap == "literal" else {},
                policy=POLICY,
            )
            pre = await main.tool("preview", request=req)
            require(
                pre["status"] == "preview"
                and not pre["execution"]["steps"]
                and pre["planning"]["graph"][-1]["capability"] == cap,
                "Preview",
            )
            refusal(await peer.tool("analyze", request=req), "invalid_reference")
            refusal(
                await main.tool(
                    "analyze", request=dict(req, policy=dict(POLICY, exclude=[cap]))
                ),
                "excluded",
            )
            results = {}
            timings = {}
            for i in range(len(ARMS)):
                arm = ARMS[(i + offset) % len(ARMS)]
                t = time.monotonic()
                if arm == "analyze":
                    out = await main.tool("analyze", request=req)
                else:
                    prompt = PROMPTS[cap][int(arm == "en")].format(query)
                    out = await main.tool(
                        "ask",
                        instruction=prompt,
                        **files,
                        inputs={},
                        policy=POLICY,
                        presentation="diagnostic",
                    )
                timings[arm] = time.monotonic() - t
                results[arm] = validate(out, cap)
            result = results["analyze"]
            require(all(r == result for r in results.values()), "Language parity")
            if offset == 0:
                require(validate(command(req, private), cap) == result, "CLI")
            output[job] = {
                "times": timings,
                "correct": correct(job, result, left, right, query),
                "response": seal(result),
            }
            with (work / f"{offset}-{job}.json").open("x") as sink:
                json.dump(result, sink)
    finally:
        for ref in refs:
            revoke(ref)
    refusal(await main.tool("analyze", request=req), "invalid_reference")
    elapsed = time.monotonic() - tick
    rss = peak(main)
    require(
        0 < rss <= POLICY["max_mib"] * 1024
        and elapsed < 120
        and all(max(job["times"].values()) < 20 for job in output.values()),
        "Resources",
    )
    return {"case": name, "jobs": output, "elapsed": elapsed, "peak": rss}


async def run(key):
    plan = pin()
    require(
        key in VERSIONS
        and json.loads(PLAN.read_bytes()) == plan
        and os.getenv("MODEL_POOL_CONSUMER") == "zone-review",
        "Pin",
    )
    base = Path(model_pool_mcp.__file__).parent
    with ZipFile(wheel(key)) as package:
        members = [
            k
            for k in package.namelist()
            if k.startswith("model_pool_mcp/") and k.endswith((".py", ".json"))
        ]
        require(
            len(members) == 56
            and all(package.read(k) == (base.parent / k).read_bytes() for k in members),
            "Wheel",
        )
    initial = network()
    engine = fingerprint()
    work = WORK / key
    work.mkdir()
    events = work / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation"),
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    private = [str(HERE.parent), str(work), "private-0-0.txt"]
    data = []
    with (work / "logs").open("xb") as logs:
        async with AsyncExitStack() as stack:
            launch = asyncio.create_subprocess_exec

            async def logged(*args, **kwargs):
                return await launch(*args, stderr=logs, **kwargs)

            with patch.object(asyncio, "create_subprocess_exec", logged):
                main = await stack.enter_async_context(connect(settings, private))
                peer = await stack.enter_async_context(
                    connect(dict(settings, MODEL_POOL_CONSUMER="zone-peer"), private)
                )
            for i, case in enumerate(cases()):
                data.append(await review(main, peer, work, private, case, i))
    log = (work / "logs").read_bytes()
    observed = sorted(events.read_text().splitlines())
    require(
        log
        and not any(k.encode() in log for k in private)
        and observed == ["server", "server", "started", "started"],
        "Observation",
    )
    require(pin() == plan and fingerprint() == engine and network() == initial, "Drift")
    return {
        "engine": engine,
        "wheel": plan["wheels"][key],
        "plan": digest(PLAN),
        "events": observed,
        "isolation": initial,
        "stderr_bytes": len(log),
        "preview": 4 * len(data),
        "cli": 4,
        "denials": 9 * len(data),
        "cases": data,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "plan":
        print(json.dumps(pin(), indent=2))
    else:
        print(json.dumps(asyncio.run(run(action)), indent=2))
