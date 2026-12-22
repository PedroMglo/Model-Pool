"""Audit every evaluation series in the historical online alarm report."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from alarm_review import FILES, SOURCE
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli

from examples.alarm_balance import CAPS, PROMPTS, balance, inputs
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

PLAN = HERE / "matrix-proof-plan.json"
ROOT = HERE.parent / "artifacts/benchmarks/v1/matrixproof"
POLICY = {
    "risk": "standard",
    "max_steps": 4,
    "max_seconds": 30,
    "max_threads": 1,
    "max_mib": 1024,
}
BUDGET = 180
STEPS = ["solve_linear", "verify:linear", "check_constraints", "verify:constraints"]


def cases():
    report = json.loads(SOURCE.read_text())
    require(
        digest(SOURCE)
        == "6269f95531552cb8c5e88350cfac315e54731c1fdb454aa1824ef2d5e6623615"
        and digest(FILES) == report["receipt"]["inventory"],
        "Source",
    )
    problems = []
    for key, entry in sorted(json.loads(FILES.read_text()).items()):
        if entry["split"] != "evaluation":
            continue
        row = report["series"][key]["results"]["online"]
        args = [
            row["events"],
            row["alerts"] - row["repeats"],
            row["fp"] + 100 * row["fn"],
            100,
        ]
        problems.append((key.split("/")[0], args, (row["tp"], row["fp"], row["fn"])))
    require(len(problems) == 23, "Missing reports")
    return problems


def receipt():
    verify()
    settings = {
        k: os.environ[k]
        for k in ["MODEL_POOL_MIN_RISK", "MODEL_POOL_MAX_STEPS", "MODEL_POOL_CONSUMER"]
    }
    require(
        settings["MODEL_POOL_MIN_RISK"] == "critical"
        and settings["MODEL_POOL_MAX_STEPS"] == "4",
        "Risk",
    )
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "network": network(),
        "settings": settings,
        "source": digest(SOURCE),
        "partition": seal(cases()),
        "prompts": PROMPTS,
        "policy": POLICY,
        "case_seconds": BUDGET,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "../examples/alarm_balance.py",
                "alarm_review.py",
                "check.py",
                "disconnected_trial.py",
                "olm_review.py",
            )
        },
        "scope": "Diagnostic on all 23 known Q02 online evaluation reports. Use aggregate event count, non-repeated alert count, loss at price 100 and no delay. Balance by rational equations and integer constraints using the same paired rows. Recount against historical cells. No labels or original cells passed to MCP. This checks accounting only. No detector qualification.",
        "criterion": "Two checked decisions on analyze, CLI and both PT/EN ask paths, alternating normal and diagnostic. Verify 4-step preview and reject 3-step budget before execution. Raising cost by one forces nonintegral cells. Require atomic abstention with four charged steps and no intermediate results. No retry or model loads.",
    }


def refusal(out, code, steps):
    e = out["execution"]
    f = out["failure_trace"]
    require(
        out["status"] == "abstain"
        and out["error"]["code"] == f["code"] == code
        and f["charged_steps"] == steps
        and f["worker_attempts"] == (2 if steps else 0)
        and not f["worker_errors"]
        and e["steps_used"] == len(steps)
        and e["models_loaded"] == e["generative_calls"] == 0
        and "critical_checks" not in e
        and not {"operations", "result", "evidence", "result_evidence"} & out.keys()
        and out["answer"] == f"Request failed ({code}).",
        "Untraced or incomplete refusal",
    )


def normal(out, cells, checks):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and not {"operations", "result", "evidence", "result_evidence"} & out.keys()
        and ex["critical_checks"] == checks
        and ex["steps_used"] == 4
        and ex["steps"] == CAPS
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and out["answer"].splitlines()[:3]
        == ["{" + str(cells) + "}", "status = sat", f"witness = {list(cells)}"],
        "Normal response",
    )


async def trial(s, j, args, expected):
    start = time.monotonic()
    data = inputs(*args)
    req = {"inputs": data, "capabilities": CAPS, "policy": POLICY}
    pre = await call(s, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and pre["planning"]["steps"]
        == [CAPS[0], "rational_substitution", CAPS[1], "integer_substitution"]
        and pre["execution"]["steps_used"]
        == pre["execution"]["models_loaded"]
        == pre["execution"]["generative_calls"]
        == 0
        and "critical_checks" not in pre["execution"],
        "Preview",
    )
    limited = await call(
        s, "analyze", {"request": {**req, "policy": {**POLICY, "max_steps": 3}}}
    )
    refusal(limited, "verification_budget", [])
    out = await call(s, "analyze", {"request": req})
    require(balance(data, out) == expected, "Main")
    checks = out["execution"]["critical_checks"]
    runs = {"analyze": out}
    for i, (lang, prompt) in enumerate(PROMPTS.items()):
        mode = "normal" if i == j % 2 else "diagnostic"
        reply = await call(
            s,
            "ask",
            {
                "inputs": data,
                "instruction": prompt,
                "policy": POLICY,
                "presentation": mode,
            },
        )
        if mode == "normal":
            normal(reply, expected, checks)
        else:
            require(balance(data, reply) == expected, "Ask")
        runs[lang] = reply
    cmd = cli(req)
    require(balance(data, cmd) == expected, "CLI")
    runs["cli"] = cmd
    bad = inputs(args[0], args[1], args[2] + 1, args[3])
    conflict = await call(
        s,
        "analyze",
        {
            "request": {
                **req,
                "inputs": bad,
                "allow_partial": True,
                "policy": {**POLICY, "include_intermediate": True},
            }
        },
    )
    refusal(conflict, "unverified", STEPS)
    elapsed = time.monotonic() - start
    require(elapsed < BUDGET, "Case limit")
    return {
        "case": j,
        "seconds": elapsed,
        "checks": seal(checks),
        "cells": seal(expected),
        "traces": {
            k: {
                "ms": v["execution"]["elapsed_ms"],
                "peak_kib": v["execution"]["peak_tree_rss_kib"],
            }
            for k, v in runs.items()
        },
    }


async def run():
    pin = receipt()
    require(pin == json.loads(PLAN.read_text()), "Changed environment")
    async with server() as (s, _):
        available = await call(s, "capabilities", {})
        require(set(CAPS) <= available["contracts"].keys(), "Missing solver")
        for j, (_, args, expected) in enumerate(cases()):
            result = await trial(s, j, args, expected)
            with (ROOT / f"case-{j}.json").open("x") as f:
                json.dump(result, f, allow_nan=False)
    require(receipt() == pin, "Drift")


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        with PLAN.open("x") as f:
            print(json.dumps(receipt(), indent=2, sort_keys=True), file=f)
    elif not sys.argv[1:]:
        asyncio.run(run())
    else:
        raise SystemExit(2)
