"""Audit package manifests on the installed MCP. No extraction, import or payload reads."""

import asyncio
import csv
import io
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from wheel_inventory import PINS, POLICY, PROMPTS, peak, wheels

from examples import archive_receipt as consumer
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks"
WORK = BASE / "v1/keyset"
BUNDLE = BASE / "verified-full-7fdVps/bundle"
WHEEL = BASE / "v1/rebuilt-keyset/model_pool_mcp-0.5.1-py3-none-any.whl"
PLAN = HERE / "keyset-plan.json"
REPORT = HERE / "results/manifest-keys.json"
CASES = WORK / "cases"
EVENTS = WORK / "events"
MARK = "__replaced_key_65ec2e__"
BUDGET = 90
CONTROL = "count"
PROTECTED = "keys"


def inventory(path):
    with ZipFile(path) as z:
        files = [x for x in z.infolist() if not x.is_dir()]
        records = [
            x
            for x in files
            if x.filename.count("/") == 1 and x.filename.endswith(".dist-info/RECORD")
        ]
        require(
            len(records) == 1
            and 0 < len(files) <= 100001
            and records[0].file_size < 8 * 1024**2,
            "Inventory limits",
        )
        record = records[0]
        observed = [
            (x.filename, x.file_size) for x in files if x.filename != record.filename
        ]
        declared = []
        own = 0
        with (
            z.open(record) as raw,
            io.TextIOWrapper(raw, encoding="utf-8", newline="") as stream,
        ):
            for name, _, size in csv.reader(stream, strict=True):
                if name == record.filename:
                    own += 1
                else:
                    require(
                        size.isascii() and size.isdecimal() and len(size) <= 18,
                        "Missing size",
                    )
                    declared.append((name, int(size)))
                require(len(declared) <= 100000, "Inventory size")
        require(own == 1 and observed and declared, "Self entry")
        return declared, observed


def substitute(rows):
    require(MARK not in {name for name, _ in rows}, "Reserved marker")
    return [(MARK, rows[0][1]), *rows[1:]]


def plan(files):
    verify()
    archive = json.loads((HERE / "results/offline-keyset.json").read_bytes())[
        "installation"
    ]["candidate"]["wheel"]
    check_install(WHEEL, archive)
    return {
        "protocol": LOCK,
        "archive": archive,
        "network": network(),
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "consumer": digest(Path(consumer.__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "wheel_inventory.py",
                "horizon_trial.py",
                "disconnected_trial.py",
                "context_migration.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
            )
        },
        "dataset": digest(PINS),
        "population": seal([k for k, _ in files]),
        "n": len(files),
        "policy": {**POLICY, "risk": "critical"},
        "case_seconds": BUDGET,
        "prompts": PROMPTS,
        "scope": "Diagnostic on the previously audited 130 wheels. File counts and size agreement inspected during design. Compare top-level RECORD (without itself) with ZIP name and advertised uncompressed size per file. Baseline count and uniqueness vs same with key membership, on original and first name replaced. Alternate order within archive pairs. Check against direct Python equality. No payload verification, authentication, deployment or promotion.",
        "controls": "Structured MCP across all pairs. Natural PT, EN and CLI on every 26th package by digest, both inputs with membership. One-step refusal and revocation on first package. No weights or retries. Preparation and all variants included in case budget.",
    }


def check_run(out, expected, protected):
    ex = out["execution"]
    require(
        ex["models_loaded"] == ex["generative_calls"] == 0 and ex["steps_used"] <= 2,
        "Forbidden operation",
    )
    if not expected:
        require(
            out["status"] == "abstain"
            and out["error"]["code"] == "identity_conflict"
            and not out.get("result")
            and not out.get("evidence")
            and out["failure_trace"]["code"] == "identity_conflict",
            "Unsafe acceptance",
        )
        return
    first, proof = out["evidence"]
    require(
        out["status"] == "ok"
        and ex["steps"] == ["stats"]
        and ex["steps_used"] == 2
        and out["result"]["verification"]
        == {"method": "integer_table_recount", "verified": True}
        and proof["depends_on"] == [first["id"]]
        and out["result_evidence"]["stats"] == [first["id"], proof["id"]]
        and first["provenance"].get("check_keys", False) is protected
        and out["result"].get("keys_checked", False) is protected,
        "Incorrect trace",
    )


async def extra_checks(client, common, expected, private, spec, total):
    import subprocess

    for prompt in PROMPTS.values():
        reply = await client.tool(
            "ask", instruction=prompt, presentation="diagnostic", **common
        )
        check_run(reply, expected, True)
        if expected:
            require(consumer.verified_bytes(reply, spec) == total, "Ask bytes")
    req = {**common, "capabilities": ["stats"]}
    p = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        timeout=25,
        check=False,
    )
    require(not any(s in p.stdout or s in p.stderr for s in private), "CLI disclosure")
    reply = json.loads(p.stdout)
    check_run(reply, expected, True)
    if expected:
        require(consumer.verified_bytes(reply, spec) == total, "CLI bytes")


async def arm(client, i, declared, observed, altered, private):
    data = substitute(observed) if altered else observed
    start = time.monotonic()
    direct = sorted(declared) == sorted(data)
    local = time.monotonic() - start
    require(direct is not altered, "Unexpected source condition")
    total = sum(amount for _, amount in declared)
    table = WORK / "input.csv"
    with table.open("w") as stream:
        consumer.write_inventory(stream, data)
    spec = consumer.inputs(declared)["table_summary"]
    token = grant(table, ttl=BUDGET)["file_ref"]
    private.extend(
        [
            token,
            spec["expected_keys_sha256"],
            table.read_text().splitlines()[1].split(",")[0],
        ]
    )
    timings = {}
    accepted = {"local": direct}
    try:
        common = {
            "file_ref": token,
            "policy": {**POLICY, "risk": "critical"},
            "inputs": {"table_summary": spec},
        }
        req = {**common, "capabilities": ["stats"]}
        if i == 0 and not altered:
            failed = await client.tool(
                "analyze",
                request={**req, "policy": {**common["policy"], "max_steps": 1}},
            )
            require(
                failed["status"] != "ok"
                and not failed.get("result")
                and not failed["execution"]["steps"],
                "One-step admission",
            )
        for mode in [CONTROL, PROTECTED] if i % 2 == 0 else [PROTECTED, CONTROL]:
            if mode == CONTROL:
                plain = {k: v for k, v in spec.items() if k != "expected_keys_sha256"}
                before = time.monotonic()
                answer = await client.tool(
                    "analyze", request={**req, "inputs": {"table_summary": plain}}
                )
                timings[mode] = time.monotonic() - before
                check_run(answer, True, False)
                accepted[mode] = answer["status"] == "ok"
                require(
                    answer["result"]["groups"]
                    == [{"key": [], "count": len(declared), "sum": str(total)}],
                    "Baseline",
                )
            else:
                answers = []

                async def tracked(name, answers=answers, **kwargs):
                    before = time.monotonic()
                    reply = await client.tool(name, **kwargs)
                    if name == "analyze":
                        timings[PROTECTED] = time.monotonic() - before
                        answers.append(reply)
                    return reply

                started = time.monotonic()
                try:
                    value = await consumer.reconcile(tracked, token, declared)
                except ValueError:
                    require(not direct and len(answers) == 1, "Unexpected rejection")
                else:
                    require(direct and value == total, "Wrong acceptance")
                timings["consumer"] = time.monotonic() - started
                check_run(answers[0], direct, True)
                accepted[mode] = answers[0]["status"] == "ok"
        if i % 26 == 0:
            await extra_checks(client, common, direct, private, spec, total)
    finally:
        revoke(token)
    if i == 0 and not altered:
        old = await client.tool("analyze", request=req)
        require(
            old["error"]["code"] == "invalid_reference"
            and not old.get("result")
            and not old["execution"]["steps"],
            "Revocation",
        )
    del private[-3:]
    return {**timings, "local": local, "same": direct, "accepted": accepted}


async def run(files):
    require(plan(files) == json.loads(PLAN.read_bytes()), "Drift")
    CASES.mkdir()
    private = [MARK, str(HERE.parent)]
    with patch.dict(
        os.environ,
        MODEL_POOL_TEST_EVENTS=str(EVENTS),
        PYTHONPATH=str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
    ):
        async with connect({}, private) as client:
            for i, (_, path) in enumerate(files):
                before = time.monotonic()
                declared, observed = inventory(path)
                row = {"entries": len(declared)}
                for changed in [True, False] if (i // 2) % 2 else [False, True]:
                    row["swap" if changed else "original"] = await arm(
                        client, i, declared, observed, changed, private
                    )
                row["elapsed"] = time.monotonic() - before
                row["peak"] = peak(client)
                require(
                    row["elapsed"] <= BUDGET
                    and row["peak"] <= POLICY["max_mib"] * 1024,
                    "Budget",
                )
                save(CASES / f"{i}.json", row)
                print(i, flush=True)


def score(files):
    require(plan(files) == json.loads(PLAN.read_bytes()), "Study drift")
    events = Counter(EVENTS.read_text().splitlines())
    require(
        events == {"cli": 10, "server": 1, "started": 11},
        "Unexpected network or model event",
    )
    rows = [json.loads((CASES / f"{i}.json").read_bytes()) for i in range(len(files))]
    methods = {}
    for arm_name in ("original", "swap"):
        require(
            all(r[arm_name]["same"] is (arm_name == "original") for r in rows),
            "Reference",
        )
        methods[arm_name] = {}
        for name in (CONTROL, PROTECTED, "local", "consumer"):
            measure = PROTECTED if name == "consumer" else name
            times = sorted(r[arm_name][name] for r in rows)
            methods[arm_name][name] = {
                "p50": median(times),
                "p95": times[123],
                "seconds": sum(times),
                "accepted": sum(r[arm_name]["accepted"][measure] for r in rows),
            }
    return {
        "plan": digest(PLAN),
        "events": dict(events),
        "rows": seal(rows),
        "archives": len(rows),
        "entries": sum(r["entries"] for r in rows),
        "methods": methods,
        "max_case_seconds": max(r["elapsed"] for r in rows),
        "sum_case_seconds": sum(r["elapsed"] for r in rows),
        "peak_server_kib": max(r["peak"] for r in rows),
    }


if __name__ == "__main__":
    files = wheels(BUNDLE)
    if sys.argv[1:] == ["plan"]:
        save(PLAN, plan(files))
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run(files))
        save(REPORT, score(files))
    elif sys.argv[1:] == ["verify"]:
        require(score(files) == json.loads(REPORT.read_bytes()), "Receipt drift")
    else:
        raise SystemExit("plan | run | verify")
