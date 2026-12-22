"""Measure dispatch time across refusals, contention and recovery in installed builds."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from wheel_inventory import PROMPTS

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execution_slot

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "requestclock"
BUILDS = ("keyset", "requestclock")
PLAN = HERE / "request-clock-plan.json"
REPORT = HERE / "results/request-clock.json"
SETTINGS = {
    "MODEL_POOL_QUEUE_MS": "1300",
    "MODEL_POOL_WAIT_MS": "0",
    "MODEL_POOL_NATIVE_SLOT": "0",
    "MODEL_POOL_QUEUE_PER_CONSUMER": "0",
    "MODEL_POOL_CONSUMER": "request-cost",
}
POLICY = {
    "max_seconds": 12,
    "max_mib": 1024,
    "max_steps": 2,
    "max_threads": 1,
    "risk": "critical",
}
N = 100000
CASES = {
    "mismatch": "identity_conflict",
    "timeout": "timeout",
    "busy": "busy",
    "recovery": None,
    "revoked": "invalid_reference",
}
CHANNELS = ("analyze", "pt", "en", "cli")
MARK = "unpublished-marker-33af2c"


def plan():
    verify()
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "isolation_probe.py",
                "context_migration.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
                "horizon_trial.py",
                "observation/sitecustomize.py",
            )
        },
        "wheels": {
            k: json.loads((HERE / f"results/offline-{k}.json").read_bytes())[
                "installation"
            ]["candidate"]["wheel"]
            for k in BUILDS
        },
        "settings": SETTINGS,
        "policy": POLICY,
        "records": N,
        "prompts": PROMPTS,
        "cases": CASES,
        "channels": list(CHANNELS),
        "case_seconds": 240,
        "scope": "Synthetic diagnostic. In each installed build use the same CSV and launcher. Compare a mismatched key set, a held shared lock with 1 s request deadline, held lock with 1.3 s queue limit, successful critical recount and revoked grant. MCP analyze, PT and EN ask and CLI analyze. One attempt each. Require unchanged refusals and counts. Report caller and dispatch time separately. No claims about model quality.",
    }


def command(req, private):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        text=True,
        input=json.dumps(req),
        capture_output=True,
        timeout=25,
        check=False,
    )
    require(not any(k in p.stdout or k in p.stderr for k in private), "CLI disclosure")
    data = json.loads(p.stdout)
    require(p.returncode == int(data["status"] != "ok"), "Unexpected CLI status")
    return data


def measure(out, case, duration):
    ex = out["execution"]
    code = CASES[case]
    require(ex["models_loaded"] == ex["generative_calls"] == 0, "Unexpected model")
    if code:
        require(
            out["status"] in ("error", "abstain")
            and out["error"]["code"] == code
            and not out.get("result")
            and not out.get("operations")
            and not out.get("evidence")
            and out["failure_trace"]["code"] == code
            and not out.get("result_evidence")
            and out["failure_trace"]["charged_steps"]
            == (["stats"] if case == "mismatch" else [])
            and ex["steps_used"] == int(case == "mismatch"),
            "Failure trace",
        )
    else:
        require(
            out["status"] == "ok"
            and ex["steps_used"] == 2
            and out["result"]["keys_checked"] is True
            and out["result"]["matched"] == N
            and out["result"]["groups"] == [{"key": [], "count": N, "sum": "1000.00"}]
            and out["evidence"][1]["depends_on"] == [out["evidence"][0]["id"]]
            and out["result_evidence"]["stats"] == [v["id"] for v in out["evidence"]]
            and ex["critical_checks"][0]["verified"] is True
            and ex["critical_checks"][0]["method"] == "integer_table_recount",
            "Missing certificate",
        )
    return {
        "status": out["status"],
        "error": code,
        "steps": ex["steps_used"],
        "phase": out.get("failure_trace", {}).get("phase"),
        "elapsed_ms": ex.get("elapsed_ms"),
        "caller_ms": duration,
    }


async def collect(client, private, case, token, expected):
    spec = {
        "unique_by": "id",
        "expected_matches": N,
        "expected_keys_sha256": expected,
        "sum_column": "amount",
    }
    policy = {**POLICY, "max_seconds": 1} if case == "timeout" else POLICY
    common = {"file_ref": token, "inputs": {"table_summary": spec}, "policy": policy}
    req = {**common, "capabilities": ["stats"]}
    rows = {}
    for channel in CHANNELS:
        start = time.monotonic_ns()
        if channel == "cli":
            out = await asyncio.to_thread(command, req, private)
        elif channel == "analyze":
            out = await client.tool("analyze", request=req)
        else:
            out = await client.tool(
                "ask", instruction=PROMPTS[channel], presentation="diagnostic", **common
            )
        rows[channel] = measure(out, case, (time.monotonic_ns() - start) / 1e6)
    return rows


def installation(build):
    pin = plan()
    require(pin == json.loads(PLAN.read_bytes()), "Protocol drift")
    check_install(
        BASE / f"rebuilt-{build}/model_pool_mcp-0.5.1-py3-none-any.whl",
        pin["wheels"][build],
    )
    return {"engine": fingerprint(), "network": network(), "plan": digest(PLAN)}


async def run(build):
    receipt = installation(build)
    before = time.monotonic()
    work = WORK / build
    work.mkdir()
    path = work / "population.csv"
    events = work / "events"
    keys = hashlib.sha256()
    with path.open("x") as f:
        f.write("id,amount,note\n")
        for i in range(N):
            key = f"k{i:06}"
            keys.update(len(key).to_bytes(4, "big") + key.encode())
            f.write(f"{key},0.01,{MARK}\n")
    token = grant(path, ttl=300)["file_ref"]
    correct = keys.hexdigest()
    bad = "0" * 64
    private = [MARK, token, str(HERE.parent), correct, bad]
    rows = {}
    try:
        with patch.dict(
            os.environ,
            MODEL_POOL_TEST_EVENTS=str(events),
            PYTHONPATH=str(HERE / "observation")
            + os.pathsep
            + os.environ["PYTHONPATH"],
        ):
            async with connect({}, private) as client:
                rows["mismatch"] = await collect(
                    client, private, "mismatch", token, bad
                )
                with execution_slot():
                    for case in ("timeout", "busy"):
                        rows[case] = await collect(
                            client, private, case, token, correct
                        )
                rows["recovery"] = await collect(
                    client, private, "recovery", token, correct
                )
                revoke(token)
                rows["revoked"] = await collect(
                    client, private, "revoked", token, correct
                )
    finally:
        if "recovery" not in rows:
            revoke(token)
    elapsed = time.monotonic() - before
    require(
        receipt == installation(build) and elapsed < plan()["case_seconds"],
        "Runtime drift",
    )
    save(
        work / "responses.json",
        {
            **receipt,
            "table": digest(path),
            "rows": rows,
            "seconds": elapsed,
            "events": dict(Counter(events.read_text().splitlines())),
        },
    )


def audit(results):
    old, new = [results[k] for k in BUILDS]
    require(old["table"] == new["table"] and old["engine"] != new["engine"], "Builds")
    for result in (old, new):
        require(
            result["events"] == {"started": 6, "server": 1, "cli": 5}
            and result["network"]
            == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
            and 0 < result["seconds"] < 240
            and set(result["rows"]) == set(CASES)
            and all(set(rows) == set(CHANNELS) for rows in result["rows"].values()),
            "Coverage",
        )
    for case, expected in CASES.items():
        for channel in CHANNELS:
            a, b = [r["rows"][case][channel] for r in (old, new)]
            require(
                all(a[k] == b[k] for k in ("status", "error", "steps", "phase")),
                "Outcome changed",
            )
            require(
                b["error"] == expected
                and b["status"]
                == {"mismatch": "abstain", "recovery": "ok"}.get(case, "error")
                and b["phase"]
                == {"mismatch": "execution", "recovery": None, "revoked": "source"}.get(
                    case, "admission"
                )
                and b["steps"] == {"mismatch": 1, "recovery": 2}.get(case, 0),
                "Charge",
            )
            ms = b["elapsed_ms"]
            require(
                type(ms) is int
                and {"timeout": 1000, "busy": 1300}.get(case, 0)
                <= ms
                <= b["caller_ms"] + 0.5,
                "Elapsed time",
            )


def aggregate():
    results = {}
    for build in BUILDS:
        root = WORK / build
        data = json.loads((root / "responses.json").read_bytes())
        require(
            data["table"] == digest(root / "population.csv")
            and data["plan"] == digest(PLAN)
            and data["events"]
            == dict(Counter((root / "events").read_text().splitlines())),
            "Receipt",
        )
        results[build] = data
    audit(results)
    return results


if __name__ == "__main__":
    with patch.dict(os.environ, SETTINGS):
        if sys.argv[1:] == ["plan"]:
            save(PLAN, plan())
        elif len(sys.argv) == 3 and sys.argv[2] in BUILDS:
            if sys.argv[1] == "run":
                asyncio.run(run(sys.argv[2]))
            elif sys.argv[1] == "check":
                data = json.loads((WORK / sys.argv[2] / "responses.json").read_bytes())
                require(
                    all(data[k] == v for k, v in installation(sys.argv[2]).items()),
                    "Environment",
                )
            else:
                raise SystemExit("Expected run or check")
        elif sys.argv[1:] == ["publish"]:
            save(REPORT, aggregate())
        elif sys.argv[1:] == ["verify"]:
            require(aggregate() == json.loads(REPORT.read_bytes()), "Measurement drift")
        else:
            raise SystemExit("plan | run BUILD | check BUILD | publish | verify")
