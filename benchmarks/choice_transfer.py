"""Direct test of fixed offline choices on three further EN to PT catalogs."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import belebele
import bitext
import dense_trial as prior
import stress_choice as study
from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from olm_review import cli
from squad_context import read

from model_pool_mcp.qualification import seal

ROOT = study.ROOT
WORK = ROOT / "transfer"
PLAN = HERE / "choice-transfer-plan.json"
APPS = ["bash", "evolution-data-server", "flatpak"]
PRIOR = (*prior.PRIOR, (prior.PLAN, prior.ROOT / "inputs"))
ARMS = [*study.FIXED, "adaptive", "e5-small-centered", "paraphrase-minilm-centered"]
JOBS = 5
LIMIT = 1200
VIEWS = {"complete": 80, "missing": 64, "partial": 64}
WHEEL = (
    HERE.parent
    / "artifacts/benchmarks/offline-full-p9bn7o4k/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
)


def inventory():
    with patch.multiple(
        prior, ROOT=ROOT, PRIOR=PRIOR, APPS=APPS, VIEWS={"complete": 80, "partial": 64}
    ):
        spec, rows, raw = prior.inventory()
    cases = []
    for app, block, view, a, b in raw:
        cases.append((app, block, view, a, b))
        if view == "partial":
            cases.append((app, block, "missing", a, [k for k in b if k in set(a)]))
    require(len(cases) == 18, "Population")
    return spec, rows, cases


def config(arm):
    if arm.endswith("-centered"):
        name = arm.removesuffix("-centered")
        args = belebele.config(name)
        args["inputs"]["alignment_mode"] = "centered"
    else:
        args = belebele.config(arm)
    if arm.endswith("-centered"):
        args["inputs"]["alignment_unit"] = "line"
    return args


def pin():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "choice-transfer", "Consumer")
    spec, _, cases = inventory()
    sealed = read(study.PLAN)
    check_install(WHEEL, sealed["wheel"])
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = bitext.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = bitext.fingerprint()
    # Only the historical F1 study has paired stress measurements under this metric.
    pairs = [
        p
        for methods in sealed["records"]["assignment"].values()
        for p in methods.values()
    ]
    choice = study.invoke(
        "--stress",
        [k for pair in pairs for k in pair],
        {**study.PROFILES["base"], "score_limit": 0.8},
    )
    require(
        choice["evaluation_choice"] == "cascade" and choice["choice"] == "assignment",
        "Frozen transfer",
    )
    return {
        "protocol": LOCK,
        "engine": engine,
        "network": network(),
        "consumer": "choice-transfer",
        "wheel": digest(WHEEL),
        "hardware": seal(
            [
                next(
                    x
                    for x in Path("/proc/cpuinfo").read_text().splitlines()
                    if x.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "sources": spec,
        "partition": seal(cases),
        "adapter": digest(Path(__file__)),
        "programs": {
            k: digest(HERE / k)
            for k in (
                "stress_choice.py",
                "stress-choice-plan.json",
                "results/stress-choice.json",
                "bitext.py",
                "belebele.py",
                "dense_trial.py",
                "reciprocal_vectors.py",
                "reciprocal_trial.py",
                "reciprocal_score.py",
                "link_cost_trial.py",
                "assignment_trial.py",
                "cascade_trial.py",
                "overlap_trial.py",
                "adaptive_trial.py",
                "localization.py",
                "olm_review.py",
                "check.py",
                "horizon_trial.py",
                "context_migration.py",
                "disconnected_trial.py",
                *(p.name for p, _ in PRIOR),
            )
        },
        "choice": choice,
        "jobs": JOBS,
        "case_seconds": LIMIT,
        "views": VIEWS,
        "arms": ARMS,
        "policy": bitext.POLICY,
        "requests": {k: config(k) for k in ARMS},
        "prompts": bitext.PROMPTS,
        "design": "Prospective supplement, three installed Portuguese applications. Exclude prior text on either side from 39 earlier catalogs. Two blocks per application. Each 80 English lines with 80 independently shuffled translations. Remove 16 shuffled targets, then also test the same missing pairs replaced with 16 unrelated candidates. Each view is paired, never an independent repeat. Rotate nine model arms and compare lexical Jaccard. No fitting, generation or retry. Preview and deny both encoders and critical risk on every arm. First block of each application also ask PT/EN and CLI on both historical choices, complete and missing views. Seal before scoring.",
        "criterion": "Compare assignment from --stress with cascade from --select on each application. Pass only with F1 >=0.80, precision >=0.98 and accepted/source >=0.50 on BOTH complete and missing. Report separate replacement stress. Require more passing applications to favor a selector. Contrast against fixed methods including both singles, paired unique hits and errors, loss 10 per wrong and one per withheld available source, latency, memory and steps. Historic profiles on newer code with one short passage per line, explicit line mode only for centered arms, no automatic qualification.",
    }


async def measure(client, refs, arm, left, right, audit, home):
    args = {"file_refs": refs, **config(arm)}
    req = {"capabilities": ["align"], **args}
    pre = await call(client, "preview", {"request": req})
    p = pre["planning"]
    mode = args["inputs"]["alignment_mode"]
    names = [
        k for k in bitext.ENCODERS if k not in args["policy"].get("exclude_models", [])
    ]
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and p["alignment_mode"] == mode
        and [s["provider"]["id"] for s in p["graph"] if s["capability"] == "embed"]
        == [k for k in names for _ in range(2)],
        "Plan",
    )
    for patch_policy, code in [
        ({"exclude_models": bitext.ENCODERS}, "model_excluded"),
        ({"risk": "critical"}, "independent_verification_unavailable"),
    ]:
        denied = await call(
            client,
            "analyze",
            {"request": {**req, "policy": {**args["policy"], **patch_policy}}},
        )
        ex = denied["execution"]
        require(
            denied.get("error", {}).get("code") == code
            and not denied.get("result")
            and not ex["steps"]
            and ex["models_loaded"] == ex["generative_calls"] == 0,
            "Denial",
        )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    seconds = time.monotonic() - start
    require(
        seconds <= bitext.POLICY["max_seconds"] and str(home) not in json.dumps(out),
        "Budget or disclosure",
    )
    if mode == "centered":
        detail = p["cost_review"]["alignment"]["centering"]
        row = prior.checked(out, names[0], mode, left, right, detail)
    else:
        row = belebele.validate(out, left, right, arm, names)
    require(
        not row.get("error") and (row["links"] or row.get("abstention")),
        "Execution failure",
    )
    if audit:
        others = [
            await call(
                client, "ask", {**args, "instruction": q, "presentation": "diagnostic"}
            )
            for q in bitext.PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        for other in others:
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
    return {
        k: v
        for k, v in row.items()
        if k in {"links", "loads", "steps", "peak", "abstention"}
    } | {"seconds": seconds, "parity": 3 if audit else 0, "denials": 2}


async def execute(jobs):
    plan = read(PLAN)
    _, rows, cases = inventory()
    with bitext.store(bitext.ENCODERS) as home:
        require(
            bitext.fingerprint() == plan["engine"] and network() == plan["network"],
            "Engine",
        )
        async with server() as (client, protocol):
            caps = await call(client, "capabilities", {})
            require(
                "centered" in caps["contracts"]["align"]["alignment_mode"], "Discovery"
            )
            for idx in jobs:
                app, block, view, a, b = cases[idx]
                start = time.monotonic()
                left, right = (
                    [rows[app][k][s] for k in keys] for s, keys in enumerate((a, b))
                )
                outputs = {"lexical": {"links": bitext.lexical(left, right)}}
                refs = []
                try:
                    for side, col in enumerate((left, right)):
                        f = home / f"{side}.txt"
                        f.write_text("\n".join(col))
                        refs.append(bitext.grant(f, ttl=LIMIT)["file_ref"])
                    n = idx % len(ARMS)
                    for arm in ARMS[n:] + ARMS[:n]:
                        audit = (
                            block == 0
                            and arm in ("cascade", "assignment")
                            and view != "partial"
                        )
                        outputs[arm] = await measure(
                            client, refs, arm, left, right, audit, home
                        )
                        print(idx, arm, round(outputs[arm]["seconds"], 2), flush=True)
                finally:
                    for ref in refs:
                        bitext.revoke(ref)
                seconds = time.monotonic() - start
                require(seconds <= LIMIT, "Case deadline")
                save(
                    WORK / f"{idx}.json",
                    {
                        "case": seal(cases[idx]),
                        "protocol": protocol,
                        "outputs": outputs,
                        "seconds": seconds,
                    },
                )


def worker(items):
    asyncio.run(execute(items))


def run():
    frozen = read(PLAN)
    require(pin() == frozen, "Drift")
    WORK.mkdir(mode=0o700)
    start = time.monotonic()
    jobs = list(range(len(inventory()[2])))
    with ProcessPoolExecutor(JOBS) as pool:
        list(pool.map(worker, [jobs[i::JOBS] for i in range(JOBS)]))
    require(pin() == frozen, "Drift")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "seconds": time.monotonic() - start,
            "files": [digest(WORK / f"{i}.json") for i in jobs],
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit(2)
