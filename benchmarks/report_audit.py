"""An external consumer reconstructs confusion tables, then checks conditional rates."""

import asyncio
import json
import math
import os
import sys
import time
from pathlib import Path
from statistics import median

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

DATA = HERE / "results/energy-transfer.json"
PLAN = HERE / "report-audit-plan.json"
LINEAR = "solve_linear"
RATE = "estimate_rate"
PROMPTS = {
    LINEAR: ["Resolve o sistema linear", "Solve the linear system"],
    RATE: ["Estimar a distribuição posterior", "Estimate the posterior distribution"],
}
POLICY = {"max_steps": 2, "max_seconds": 30, "max_threads": 1, "max_mib": 1024}
LIMIT = 240


def cases():
    source = json.loads(DATA.read_text())
    for origin, spec in source["receipt"]["sources"].items():
        for series in spec["series"]:
            group = source["series"][series]
            for price, group_by_price in group["comparisons"].items():
                for name, row in group_by_price["methods"].items():
                    if name in ("always", "never") or name.startswith("without_"):
                        continue
                    require(not row["failed"], "Incomplete report")
                    yield (
                        origin,
                        series,
                        int(price),
                        name,
                        group["cases"],
                        group["excesses"],
                        row,
                    )


def linear_inputs(n, events, alerts, loss, miss):
    # Unknowns ordered as TP, FP, FN, TN. Supply no individual cells.
    return {
        "matrix": [[1, 1, 1, 1], [1, 0, 1, 0], [1, 1, 0, 0], [0, 1, miss, 0]],
        "values": [n, events, alerts, loss],
    }


def cells(result):
    require(
        result["verification"] == {"method": "rational_substitution", "verified": True},
        "Missing certificate",
    )
    values = result["rational_values"]
    require(
        len(values) == 4 and all(s.isascii() and s.isdecimal() for s in values),
        "Non-count solution",
    )
    return tuple(map(int, values))


def integer_beta_cdf(x, a, b):
    # Sum binomial terms. The derivative telescopes to the normalized beta
    # density for integer a,b, with the CDF zero at the left endpoint.
    require(0 < x < 1 and a >= 1 and b >= 1, "Beta support")
    n = a + b - 1
    left, right = math.log(x), math.log1p(-x)
    return math.fsum(
        math.exp(math.log(math.comb(n, k)) + k * left + (n - k) * right)
        for k in range(a, n + 1)
    )


def verify_rate(result, true, false):
    a, b = 1 + true, 1 + false
    lo, hi = result["interval_95"]
    require(
        (result["alpha"], result["beta"]) == (a, b)
        and abs(result["mean"] - a / (a + b)) < 1e-14
        and 0 < lo < hi < 1,
        "Posterior parameters",
    )
    err = max(
        abs(integer_beta_cdf(lo, a, b) - 0.025), abs(integer_beta_cdf(hi, a, b) - 0.975)
    )
    require(err <= 1e-9, "Quantile mismatch")
    return err


def plan():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "report-audit", "Consumer")
    partitions = {}
    for origin, series, price, name, _, _, row in cases():
        partitions.setdefault(origin, []).append(
            [series, price, name, row["tp"] + row["fp"]]
        )
    return {
        "protocol": LOCK,
        "dataset": digest(DATA),
        "engine": fingerprint(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "report_audit.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "olm_review.py",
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
        "partitions": {k: seal(v) for k, v in partitions.items()},
        "prompts": PROMPTS,
        "policy": POLICY,
        "case_seconds": LIMIT,
        "isolation": network(),
        "scope": "Replay of known Q01 aggregate data. All series, supplied rules, two worker strategies and available prices. Exclude constant controls and leave-one-out replays. No claims of independent transfer or iid alert outcomes.",
        "method": "For each row reconstruct TP, FP, FN, TN from population, events, alert volume and cost. Critical risk with exact verification. Reconcile with held-back cells. Reject negative or fractional counts at consumer. Given 1 to 1024 alerts, evaluate a descriptive uniform-prior posterior for precision under standard risk only. Check both quantiles by binomial summation within 1e-9. Never split batches or invent observations. Track empty and oversize inputs. No automatic decision about future quality.",
        "audit": "Preview and analyze every eligible request. Require refusal with one step for exact critical checks and with critical risk for posterior estimation. Audit PT, EN and CLI plus an inconsistent table on first case of each series. Network isolated. Dedicated empty store. No model or generation.",
    }


async def examine(client, key, inputs, audit, private):
    policy = {**POLICY, "risk": "critical" if key == LINEAR else "standard"}
    args = {"inputs": inputs, "policy": policy}
    req = {"capabilities": [key], **args}
    plan = await client.tool("preview", request=req)
    require(plan["status"] == "preview" and not plan["execution"]["steps"], "Preview")
    denied = await client.tool(
        "analyze",
        request={
            **req,
            "policy": {
                **policy,
                "risk": "critical",
                "max_steps": 1 if key == LINEAR else 2,
            },
        },
    )
    require(
        denied["status"] == "abstain"
        and not denied.get("result")
        and not denied["execution"]["steps"],
        "Unsafe operation",
    )
    before = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - before
    run = out["execution"]
    evidence = out["evidence"]
    ids = [r["id"] for r in evidence]
    require(
        out["status"] == "ok"
        and run["steps"] == [key]
        and run["steps_used"] == len(ids)
        and evidence[0]["capability"] == key
        and list(out["result_evidence"].values()) == [ids]
        and run["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024
        and elapsed < POLICY["max_seconds"]
        and not run["models_loaded"]
        and not run["generative_calls"],
        "Trace or budget",
    )
    if key == LINEAR:
        require(
            len(ids) == 2
            and evidence[-1]["depends_on"] == ids[:1]
            and evidence[-1]["capability"] == "rational_substitution",
            "Verification trace",
        )
    if audit:
        others = [
            await client.tool("ask", instruction=q, presentation="diagnostic", **args)
            for q in PROMPTS[key]
        ]
        others.append(await asyncio.to_thread(cli, req))
        require(all(s not in json.dumps(others) for s in private), "Disclosure")
        for other in others:
            require(
                other["status"] == "ok"
                and other["result"] == out["result"]
                and other["execution"]["steps"] == [key]
                and not other["execution"]["models_loaded"]
                and not other["execution"]["generative_calls"],
                "Interface disagreement",
            )
        if key == LINEAR:
            bad = {
                "matrix": [*inputs["matrix"], inputs["matrix"][0]],
                "values": [*inputs["values"], inputs["values"][0] + 1],
            }
            conflict = await client.tool("analyze", request={**req, "inputs": bad})
            require(
                conflict["status"] == "abstain" and not conflict.get("result"),
                "Inconsistent aggregate",
            )
    return out["result"], {
        "seconds": elapsed,
        "peak": run["peak_tree_rss_kib"],
        "audit": audit,
    }


def summarize(rows):
    times = sorted(r["seconds"] for r in rows)
    return {
        "cases": len(rows),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max_seconds": max(times),
        "seconds": sum(times),
        "peak": max(r["peak"] for r in rows),
        "parity": 3 * sum(r["audit"] for r in rows),
        "refusals": len(rows),
        "traced": len(rows),
        "evidence": seal(rows),
    }


async def run():
    start = time.monotonic()
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Drift")
    marker = "private_report_d8981e"
    private = [str(HERE.parent), marker]
    (Path(os.environ["MODEL_POOL_HOME"]) / marker).touch()
    stats = {}
    checked = set()
    longest = 0
    async with connect({}, private) as client:
        overhead = time.monotonic() - start
        for origin, series, price, name, n, events, row in cases():
            t = time.monotonic()
            group = stats.setdefault(
                origin,
                {LINEAR: [], RATE: [], "oversize": 0, "empty": 0, "max_cdf_error": 0.0},
            )
            key = [series, price, name]
            eq = linear_inputs(n, events, row["tp"] + row["fp"], row["cost"], price)
            result, record = await examine(
                client, LINEAR, eq, (series, LINEAR) not in checked, private
            )
            checked.add((series, LINEAR))
            counts = cells(result)
            require(
                counts == tuple(row[k] for k in ("tp", "fp", "fn", "tn")),
                "Cell disagreement",
            )
            group[LINEAR].append({**record, "key": key, "result": seal(result)})
            true, false, _, _ = counts
            if true + false == 0:
                group["empty"] += 1
            elif true + false > 1024:
                group["oversize"] += 1
            else:
                result, record = await examine(
                    client,
                    RATE,
                    {"values": [1] * true + [0] * false},
                    (series, RATE) not in checked,
                    private,
                )
                checked.add((series, RATE))
                error = verify_rate(result, true, false)
                group["max_cdf_error"] = max(group["max_cdf_error"], error)
                group[RATE].append({**record, "key": key, "result": seal(result)})
            longest = max(longest, time.monotonic() - t)
    before = time.monotonic()
    for group in stats.values():
        for k in (LINEAR, RATE):
            group[k] = summarize(group[k])
    require(plan() == pin, "Changed engine or data")
    total = longest + overhead + time.monotonic() - before
    require(total < LIMIT, "Case deadline")
    return {"receipt": pin, "max_case": total, "origins": stats}


if __name__ == "__main__":
    action = sys.argv[1]
    require(action in ("plan", "run"), "Unknown action")
    print(
        json.dumps(
            plan() if action == "plan" else asyncio.run(run()),
            indent=2,
            allow_nan=False,
        )
    )
