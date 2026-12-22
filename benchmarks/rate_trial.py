"""Replay UCI meter event histories through two installed wheels without network."""

import asyncio
import json
import math
import sys
import time
from statistics import median

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install, cli
from disconnected_trial import network
from meter_trial import POLICY, PROMPTS, energy, tasks

from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1"
PLAN = HERE / "rate-proof-plan.json"
CAP = "estimate_rate"
BASE = POLICY | {"include_intermediate": True}
CRIT = BASE | {"risk": "critical"}


def plan(cases):
    verify()
    wheels = {
        tag: ROOT / tag / "1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
        for tag in ("workeruid", "rateproof")
    }
    require(
        digest(wheels["workeruid"])
        == json.loads((HERE / "results/source-workeruid.json").read_bytes())["wheel"],
        "Baseline",
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "wheels": {k: digest(v) for k, v in wheels.items()},
        "files": {
            f: digest(HERE / f)
            for f in (
                "rate_trial.py",
                "meter_trial.py",
                "energy_transfer.py",
                "disconnected_trial.py",
                "context_migration.py",
                "check.py",
            )
        },
        "sources": energy.SOURCES,
        "requests": seal(cases),
        "prompts": PROMPTS[CAP],
        "policy": BASE,
        "critical": CRIT,
        "scope": "Diagnostic replay only. Compare unchanged standard results and critical admission on all 32 historical meter windows. Replay both languages, CLI on first of each origin and budget refusal on the candidate. Validate bounds by an independent negative binomial sum. No prediction, iid test or promotion.",
    }


def validate(row, values, critical):
    require(row["status"] == "ok", "Outcome")
    ex = row["execution"]
    require(
        ex["steps_used"] == 1 + critical
        and ex["models_loaded"] == ex["generative_calls"] == 0,
        "Work",
    )
    result = row["result"].copy()
    a, b = 1 + sum(values), 1 + values.count(0)
    require(
        (result["alpha"], result["beta"], result["mean"]) == (a, b, a / (a + b))
        and result["limitations"],
        "Counts",
    )
    if critical:
        v = result.pop("verification")
        require(
            v["method"] == "integer_binomial_tails"
            and v["verified"] is True
            and v["observations"] == 96
            and v["successes"] == a - 1
            and v["mean_ratio"] == [a, a + b]
            and v["cdf_targets_over_40"] == [1, 39],
            "Proof",
        )
        require(
            row["result_evidence"] == {"posterior": ["e0", "e1"]}
            and row["evidence"][1]["value"] == v
            and row["evidence"][1]["depends_on"] == ["e0"],
            "Evidence",
        )
        d = v["interval_scale"]
        require(d == 10**13, "Scale")
        for (lo, hi), quant, target in zip(
            v["interval_brackets"], result["interval_95"], (1, 39), strict=True
        ):
            num, den = quant.as_integer_ratio()
            require(
                0 < lo < hi < d
                and lo * den <= num * d <= hi * den
                and max(hi * den - num * d, num * d - lo * den) <= 10 * den,
                "Bounds",
            )
            for x, sign in ((lo, -1), (hi, 1)):
                # a successes before b failures, grouped by the number of failures before the final success.
                count = x**a * sum(
                    math.comb(a + k - 1, k) * (d - x) ** k * d ** (b - 1 - k)
                    for k in range(b)
                )
                require(
                    sign * (40 * count - target * d ** (a + b - 1)) >= 0,
                    "Tail probability",
                )
    return result


async def run(tag, cases, spec):
    wheel = ROOT / tag / "1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
    installed = check_install(wheel, spec["wheels"][tag])
    candidate = tag == "rateproof"
    rows = {}
    async with server() as (session, version):
        for (origin, i, _, _), data in cases:
            q = {"inputs": data, "capabilities": [CAP], "policy": BASE}
            record = {}
            for mode, policy in (("standard", BASE), ("critical", CRIT)):
                start = time.monotonic()
                r = await call(session, "analyze", {"request": q | {"policy": policy}})
                record[mode] = time.monotonic() - start
                if mode == "standard":
                    expected = validate(r, data["values"], False)
                    record["estimate"] = seal(expected)
                elif not candidate:
                    require(
                        r["status"] == "abstain"
                        and r["error"]["code"] == "independent_verification_unavailable"
                        and not r["execution"]["steps_used"]
                        and "result" not in r,
                        "Previous critical",
                    )
                else:
                    require(validate(r, data["values"], True) == expected, "Parity")
                    record["proof"] = seal(r["result"]["verification"])
            if candidate:
                limited = await call(
                    session,
                    "analyze",
                    {"request": q | {"policy": CRIT | {"max_steps": 1}}},
                )
                require(
                    limited["error"]["code"] == "verification_budget"
                    and limited["execution"]["steps_used"] == 0
                    and "result" not in limited,
                    "Budget",
                )
                for lang in ("pt", "en"):
                    out = await call(
                        session,
                        "ask",
                        {
                            "instruction": PROMPTS[CAP][lang][i % 4],
                            "inputs": data,
                            "policy": CRIT,
                            "presentation": "diagnostic",
                        },
                    )
                    require(
                        validate(out, data["values"], True) == expected
                        and seal(out["result"]["verification"]) == record["proof"],
                        "Language",
                    )
                if not i:
                    out = cli("analyze", q | {"policy": CRIT})
                    require(
                        validate(out, data["values"], True) == expected
                        and seal(out["result"]["verification"]) == record["proof"],
                        "CLI",
                    )
            rows[f"{origin}-{i}"] = record
    return {
        "results": rows,
        "protocol": version,
        "files": installed,
        "plan": digest(PLAN),
        "wheel": digest(wheel),
        "median_seconds": {
            key: median(row[key] for row in rows.values())
            for key in ("standard", "critical")
        },
    }


if __name__ == "__main__":
    tag = sys.argv[1]
    cases = [(key, data) for key, data in tasks(energy.load()) if key[2] == CAP]
    spec = plan(cases)
    if tag == "pin":
        with PLAN.open("x") as f:
            print(json.dumps(spec, indent=2), file=f)
    elif tag == "combine":
        require(spec == json.loads(PLAN.read_bytes()), "Frozen plan")
        folder = HERE.parent / "artifacts/benchmarks/v1/rate-proof"
        labels = ("workeruid", "rateproof")
        receipts = {
            k: json.loads((folder / (k + "-final.json")).read_bytes()) for k in labels
        }
        groups = {k: v.pop("results") for k, v in receipts.items()}
        expected = {f"{origin}-{i}" for (origin, i, _, _), _ in cases}
        require(all(set(v) == expected for v in groups.values()), "Window coverage")
        outcomes = {
            k: {label: groups[label][k] for label in labels} for k in sorted(expected)
        }
        print(json.dumps({"receipts": receipts, "outcomes": outcomes}, indent=2))
    else:
        require(spec == json.loads(PLAN.read_bytes()), "Frozen plan")
        print(json.dumps(asyncio.run(run(tag, cases, spec)), indent=2))
