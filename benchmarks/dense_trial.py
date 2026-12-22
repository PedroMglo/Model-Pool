"""Direct MCP measurement of centered line alignment, independently shuffled catalogs."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import bitext
import centering_vectors as old
import overlap_trial
import reciprocal_trial as prior
import reciprocal_vectors as base
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save
from olm_review import cli
from squad_context import read

from model_pool_mcp.qualification import seal

ROOT = base.ROOT.parent / "dense"
PLAN = HERE / "dense-plan.json"
WORK = ROOT / "predictions"
PRIOR = (*old.PRIOR, (old.INDEX, old.ROOT / "inputs"))
APPS = ["gtk30-properties", "orca", "anaconda"]
VIEWS = {**prior.VIEWS, "intermediate": 48}
ARMS = {
    name + "-" + mode: (name, mode)
    for name in bitext.ENCODERS
    for mode in ("reciprocal", "centered")
}
TEAM = "e5-small-centered"
JOBS = 5


def inventory():
    with (
        patch.multiple(base, ROOT=ROOT, PRIOR=PRIOR, APPS=APPS, BLOCKS=2),
        patch.object(prior, "VIEWS", VIEWS),
    ):
        spec, rows = base.inventory()
        cases = list(prior.groups(rows))
    return spec, rows, cases


def plan():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "line-pairing", "Consumer")
    spec, _, cases = inventory()
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = bitext.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = bitext.fingerprint()
    wheel = (
        HERE.parent
        / "artifacts/benchmarks/offline-full-v88l6wur/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
    )
    require(
        digest(wheel) == read(wheel.parent.parent / "candidate.json")["wheel"], "Wheel"
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "consumer": "line-pairing",
        "engine": engine,
        "wheel": digest(wheel),
        "sources": spec,
        "partition": seal(cases),
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "jobs": JOBS,
        "arms": list(ARMS),
        "views": VIEWS,
        "policy": bitext.POLICY,
        "programs": {
            k: digest(HERE / k)
            for k in (
                "dense_trial.py",
                "bitext.py",
                "overlap_trial.py",
                "reciprocal_vectors.py",
                "reciprocal_trial.py",
                "reciprocal_score.py",
                "check.py",
                "olm_review.py",
                "localization.py",
                "link_cost_trial.py",
                "assignment_trial.py",
                "centering_vectors.py",
                "horizon_trial.py",
                "disconnected_trial.py",
                "results/centering.json",
                *(p.name for p, _ in PRIOR),
            )
        },
        "design": "Exclude both languages from 36 previous catalogs and ambiguous pairs. Three new applications, two blocks of 80 per app, 80/64/48/16/0 translations present and 80 candidates per block. Rotate four direct method orders. Same ceiling per request. Audit denials for every arm. Ask PT/EN and CLI parity for centered E5 on the first complete and disjoint block per app. Lexical computed locally. No tuning. Seal all predictions before scoring.",
        "decision": "Primary E5 centered vs E5 reciprocal on complete lists. Require strictly lower loss (ten per wrong, one per withheld available), >=98% precision and >=50% source coverage on each app, no links when disjoint. Also report raw and centered MiniLM and Jaccard, same checks on partial lists, intermediate and sparse stresses separately, parity and cost. No automatic promotion.",
    }


def checked(out, name, mode, left, right, limits):
    if out["status"] == "abstain":
        return overlap_trial.validate(
            out, left, right, "guarded" if mode == "centered" else name, [name]
        )
    require(out["status"] == "ok", "Failed call")
    row = bitext.check(out, left, right, [name], mode)
    r = out["result"]
    require(r["alignment_unit"] == "line" and len(row["links"]) > 0, "Line unit")
    if mode == "centered":
        detail = r["centering"]
        require(
            all(detail[k] == v for k, v in limits.items())
            and 48
            <= len(row["links"])
            == detail["separated_pairs"]
            <= detail["reciprocal_pairs"]
            <= 80,
            "Support",
        )
        for hit in r["alignments"]:
            ev = hit["centering"]
            require(
                0.05 <= ev["separation"] <= 1
                and 0 <= ev["support"] <= 1
                and ev["score"] == ev["separation"] + 1.5 * ev["support"] >= 1.05,
                "Score",
            )
    return row


async def measure(client, refs, home, arm, left, right, audit):
    name, mode = ARMS[arm]
    args = {
        "file_refs": refs,
        "inputs": {
            "alignment_mode": mode,
            "alignment_unit": "line",
            "alignment_overflow": "pool",
        },
        "policy": {
            **bitext.POLICY,
            "exclude_models": [m for m in bitext.ENCODERS if m != name],
        },
    }
    req = {"capabilities": ["align"], **args}
    pre = await call(client, "preview", {"request": req})
    p = pre["planning"]
    limits = p["cost_review"]["alignment"].get("centering")
    require(
        pre["status"] == "preview"
        and not pre["execution"]["models_loaded"]
        and p["alignment_mode"] == mode
        and [k["provider"]["id"] for k in p["graph"] if k["capability"] == "embed"]
        == [name, name]
        and p["cost_review"]["required_steps"] == 11
        and (bool(limits) == (mode == "centered")),
        "Preview",
    )
    for patch_policy, code in [
        ({"exclude_models": bitext.ENCODERS}, "model_excluded"),
        ({"max_steps": 10}, "step_budget"),
        ({"risk": "critical"}, "independent_verification_unavailable"),
    ]:
        refused = await call(
            client,
            "analyze",
            {"request": {**req, "policy": {**args["policy"], **patch_policy}}},
        )
        ex = refused["execution"]
        require(
            refused.get("error", {}).get("code") == code
            and not refused.get("result")
            and not ex["steps"]
            and ex["models_loaded"] == ex["generative_calls"] == 0,
            "Denial",
        )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    require(
        elapsed <= bitext.POLICY["max_seconds"] and str(home) not in json.dumps(out),
        "Budget or disclosure",
    )
    row = checked(out, name, mode, left, right, limits)
    if audit:
        alternatives = [
            await call(
                client, "ask", {**args, "instruction": q, "presentation": "diagnostic"}
            )
            for q in bitext.PROMPTS
        ]
        alternatives.append(await asyncio.to_thread(cli, req))
        for other in alternatives:
            require(
                str(home) not in json.dumps(other)
                and all(
                    other.get(k) == out.get(k) for k in ("status", "result", "error")
                )
                and all(
                    other["execution"].get(k) == out["execution"].get(k)
                    for k in ("models_loaded", "steps_used", "generative_calls")
                ),
                "Parity",
            )
    return {**row, "seconds": elapsed, "parity": 3 if audit else 0, "denials": 3}


async def execute(jobs):
    pin = read(PLAN)
    _, rows, cases = inventory()
    with bitext.store(bitext.ENCODERS) as home:
        require(
            bitext.fingerprint() == pin["engine"] and network() == pin["network"],
            "Engine",
        )
        async with server() as (client, version):
            info = await call(client, "capabilities", {})
            require(
                "centered" in info["contracts"]["align"]["alignment_mode"], "Discovery"
            )
            for idx in jobs:
                app, i, view, a, b = cases[idx]
                left, right = (
                    [rows[app][k][s] for k in keys] for s, keys in enumerate((a, b))
                )
                refs = []
                outputs = {"lexical": {"links": bitext.lexical(left, right)}}
                try:
                    for side, col in enumerate((left, right)):
                        f = home / f"{side}.txt"
                        f.write_text("\n".join(col))
                        refs.append(
                            bitext.grant(f, ttl=bitext.CASE_SECONDS)["file_ref"]
                        )
                    n = idx % len(ARMS)
                    for arm in list(ARMS)[n:] + list(ARMS)[:n]:
                        audit = (
                            i == 0 and arm == TEAM and view in ("complete", "disjoint")
                        )
                        outputs[arm] = await measure(
                            client, refs, home, arm, left, right, audit
                        )
                finally:
                    for ref in refs:
                        bitext.revoke(ref)
                save(
                    WORK / f"{idx}.json",
                    {"case": seal(cases[idx]), "protocol": version, "outputs": outputs},
                )
                print(idx, flush=True)


def worker(jobs):
    asyncio.run(execute(jobs))


def run():
    pin = plan()
    require(pin == read(PLAN), "Plan drift")
    jobs = list(range(len(inventory()[2])))
    WORK.mkdir(mode=0o700)
    start = time.monotonic()
    with ProcessPoolExecutor(JOBS) as pool:
        list(pool.map(worker, [jobs[i::JOBS] for i in range(JOBS)]))
    require(plan() == pin, "Drift")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "seconds": time.monotonic() - start,
            "files": [digest(WORK / f"{i}.json") for i in jobs],
        },
    )


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        save(PLAN, plan())
    elif sys.argv[1] == "run":
        run()
    else:
        raise SystemExit(2)
