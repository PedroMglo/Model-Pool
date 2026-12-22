"""Cross-domain audit of a two-decision consumer over COCO archive metadata."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from check import HERE, LOCK, call, digest, require, server, verify
from coco_inventory import ANNOTATIONS, IMAGES, INDEX, MEMBER, checked
from disconnected_trial import network
from olm_review import cli
from package_review import greedy, project, save
from selection_stdio import LIMITS, PROMPTS

from examples import review_budget
from model_pool_mcp.contracts import Inputs
from model_pool_mcp.graph import independently_verify
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/exactdisplay/queues"
PLAN = HERE / "image-review-plan.json"
CAP = "optimize_selection"
SLOTS = 20
PERCENT = 18
LIMIT = 240


def freeze():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "image-review", "Consumer")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "consumer": digest(Path(review_budget.__file__)),
        "engine": fingerprint(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "coco_inventory.py",
                "disconnected_trial.py",
                "selection_stdio.py",
                "olm_review.py",
                "package_review.py",
            )
        },
        "inventory": digest(INDEX),
        "network": network(),
        "policy": LIMITS,
        "slots": SLOTS,
        "percent": PERCENT,
        "prompts": PROMPTS,
        "case_seconds": LIMIT,
        "population": "COCO 2017 validation metadata, 5000 items sorted by filename in 50 consecutive disjoint queues of 100. Prior M02 population. Diagnostic only.",
        "design": "Each JPEG costs its uncompressed archive member size rounded up to KiB. Maximize annotation records reviewed, crowds count once. Simulated 18 percent of total KiB floored, at most 20 images. Verified stats determines transfer budget. No actual transfer or inference.",
        "comparison": "Alternating order of standard CP-SAT and critical CP-SAT plus DP via analyze. Critical PT/EN ask, CLI, one-step denial and ratio greedy for every queue. Validate equality of objective, feasibility and proof links. Repeat only the reference DP once locally on the saved proposal to time verification. Separate first queue, no retries. Include shared setup in first queue.",
    }


def queues():
    with ZipFile(checked(ANNOTATIONS)) as z:
        raw = json.loads(z.read(MEMBER))
    counts = Counter(a["image_id"] for a in raw["annotations"])
    files = {x["file_name"]: x["id"] for x in raw["images"]}
    require(
        len(files) == len(set(files.values())) == 5000
        and set(counts) <= set(files.values()),
        "IDs",
    )
    with ZipFile(checked(IMAGES)) as z:
        rows = [
            (
                (z.getinfo("val2017/" + name).file_size + 1023) // 1024,
                counts[files[name]],
            )
            for name in sorted(files)
        ]
    for start in range(0, len(rows), 100):
        weights, values = zip(*rows[start : start + 100], strict=True)
        yield list(weights), list(values)


async def measure(client, idx, weights, values):
    data = {
        "weights": weights,
        "values": values,
        "capacity": sum(weights) * PERCENT // 100,
        "selection_max_items": SLOTS,
    }
    base = {"capabilities": [CAP], "inputs": data, "policy": LIMITS}
    req = {**base, "policy": {**LIMITS, "risk": "critical"}}
    control = greedy(weights, values, data["capacity"], SLOTS)
    metrics = {}

    async def timed(tool, args):
        tick = time.monotonic()
        out = await call(client, tool, args)
        elapsed = time.monotonic() - tick
        if tool == "analyze":
            r = args["request"]
            mode = "stats" if r["capabilities"] == ["stats"] else r["policy"]["risk"]
            ex = out["execution"]
            require(
                out["status"] == "ok"
                and ex["models_loaded"] == ex["generative_calls"] == 0
                and ex["steps_used"] == (1 if mode == "standard" else 2),
                "Execution",
            )
            require(
                mode not in metrics
                and elapsed <= LIMITS["max_seconds"]
                and ex["peak_tree_rss_kib"] <= LIMITS["max_mib"] * 1024,
                "Limits",
            )
            metrics[mode] = {"seconds": elapsed, "peak": ex["peak_tree_rss_kib"]}
            if mode == "critical":
                require(r == req, "Consumer budget")
                project(out, data)
        return out

    for arm in ("standard", "critical") if idx % 2 == 0 else ("critical", "standard"):
        if arm == "critical":
            chosen = await review_budget.plan(
                timed, weights, values, PERCENT, SLOTS, LIMITS
            )
        else:
            preview = await timed("preview", {"request": base})
            require(
                preview["status"] == "preview"
                and preview["planning"]["risk"] == "standard",
                "Standard admission",
            )
            standard = await timed("analyze", {"request": base})
    value = chosen["total_value"]
    proposal = standard["result"]
    require(
        proposal["status"] == "OPTIMAL"
        and "verification" not in proposal
        and proposal["total_value"] == value >= control,
        "Proposal",
    )
    fields = Inputs(**data)
    tick = time.monotonic()
    require(
        independently_verify("optimize", proposal, fields) == "knapsack_dp", "Reference"
    )
    proof = time.monotonic() - tick
    for prompt, word in zip(PROMPTS, ("valor", "value"), strict=True):
        other = await call(
            client,
            "ask",
            {
                "instruction": prompt,
                "inputs": data,
                "presentation": "diagnostic",
                "policy": req["policy"],
            },
        )
        require(
            project(other, data)["value"] == value
            and other["answer"].endswith(f"{word} {value}"),
            "Ask",
        )
    require(project(await asyncio.to_thread(cli, req), data)["value"] == value, "CLI")
    denied = await call(
        client,
        "analyze",
        {"request": {**req, "policy": {**req["policy"], "max_steps": 1}}},
    )
    require(
        denied["status"] == "abstain"
        and denied["error"]["code"] == "verification_budget"
        and denied["failure_trace"]["worker_attempts"] == 0
        and not denied.get("result"),
        "Denial",
    )
    return {
        "group": idx,
        "capacity": data["capacity"],
        "used": sum(weights[i] for i in chosen["selected"]),
        "selected": len(chosen["selected"]),
        "optimum": value,
        "greedy": control,
        "proof_seconds": proof,
        **metrics,
        "verified": 4,
        "denied": 1,
        "queue": seal(data),
    }


async def run():
    start = time.monotonic()
    require(freeze() == json.loads(PLAN.read_text()), "Drift")
    ROOT.mkdir(mode=0o700)
    inputs = list(queues())
    require(len(inputs) == 50, "Coverage")
    async with server() as (client, _):
        caps = await call(client, "capabilities", {})
        require(
            caps["contracts"]["stats"]["critical_values"]["critical_verification"]
            == "integer_moments"
            and "selection_max_items" in caps["contracts"][CAP],
            "Discovery",
        )
        for idx, (w, v) in enumerate(inputs):
            row = await measure(client, idx, w, v)
            row["elapsed"] = time.monotonic() - start
            require(row["elapsed"] <= LIMIT, "Case deadline")
            save(ROOT / str(idx), row)
            print(idx, round(row["elapsed"], 2), file=sys.stderr, flush=True)
            start = time.monotonic()
    require(freeze() == json.loads(PLAN.read_text()), "Drift")
    save(ROOT / "sealed.json", [digest(ROOT / str(i)) for i in range(50)])


def summary(rows):
    require(
        [r["group"] for r in rows] == list(range(50))
        and len({r["queue"] for r in rows}) == 50,
        "Groups",
    )
    require(
        all(
            r["verified"] == 4
            and r["denied"] == 1
            and 0 < r["elapsed"] <= LIMIT
            and 0 < r["selected"] <= SLOTS
            and 0 < r["used"] <= r["capacity"]
            and 0 <= r["greedy"] <= r["optimum"]
            and 0 < r["proof_seconds"] < r["elapsed"]
            and all(
                0 < r[k]["seconds"] <= LIMITS["max_seconds"]
                for k in ("standard", "stats", "critical")
            )
            for r in rows
        ),
        "Invalid observation",
    )
    warm = rows[1:]
    return {
        "verified": sum(r["verified"] for r in rows),
        "denied": sum(r["denied"] for r in rows),
        "wins": sum(r["optimum"] > r["greedy"] for r in rows),
        "optimum": sum(r["optimum"] for r in rows),
        "greedy": sum(r["greedy"] for r in rows),
        "warm_paired_delta_ms": 1000
        * median(r["critical"]["seconds"] - r["standard"]["seconds"] for r in warm),
        "warm_proof_ms": 1000 * median(r["proof_seconds"] for r in warm),
        "warm_median_ms": {
            k: 1000 * median(r[k]["seconds"] for r in warm)
            for k in ("stats", "standard", "critical")
        },
    }


def score():
    require(freeze() == json.loads(PLAN.read_text()), "Plan")
    pins = json.loads((ROOT / "sealed.json").read_text())
    require(pins == [digest(ROOT / str(i)) for i in range(50)], "Changed results")
    rows = [json.loads((ROOT / str(i)).read_text()) for i in range(50)]
    return {
        "plan": digest(PLAN),
        "observations": seal(pins),
        "rows": rows,
        "summary": summary(rows),
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(), indent=2))
    else:
        raise SystemExit("plan | run | score")
