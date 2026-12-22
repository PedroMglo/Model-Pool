"""Replay the frozen bilingual quantities study with explicit evidence receipts."""

import asyncio
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import bitext
import units_trial as prior
from check import HERE, LOCK, call, digest, require, server, verify
from delivery import read, tree
from disconnected_trial import network
from horizon_trial import save

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "alignment-trace-plan.json"
ROOT = HERE.parent / "artifacts/benchmarks/v1/evidencecheck"
DONE = ROOT / "sealed.json"
JOBS = 3
CONSUMER = "alignment-review"
TIME = 1200


def groups():
    plan = read(prior.PLAN)
    require(digest(prior.LOCAL) == plan["input"], "Source")
    items = prior.blocks(read(prior.LOCAL)["rows"])
    controls = prior.accounting()
    require(
        seal(items) == plan["partition"] and seal(controls) == plan["accounting"],
        "Lists",
    )
    return [*items, {"name": "accounting", "i": 0, "views": controls}]


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    old = read(prior.PLAN)
    reference = HERE / "results/units.json"
    install = HERE / "results/offline-evidencecheck.json"
    wheel = ROOT.parent / "rebuilt-evidencecheck/model_pool_mcp-0.5.1-py3-none-any.whl"
    require(
        old["lock"] == LOCK
        and prior.receipt() == read(reference)["receipt"] == read(prior.WORK / "seal")
        and all(digest(HERE / (p + ".py")) == d for p, d in old["helpers"].items())
        and all(prior.config(arm) == cfg for arm, cfg in old["arms"].items()),
        "Reference",
    )
    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix))
        and digest(wheel) == read(install)["installation"]["candidate"]["wheel"],
        "Installation",
    )
    with ZipFile(wheel) as z:
        require(
            tree(package)
            == {
                k.split("/", 1)[1]: hashlib.sha256(z.read(k)).hexdigest()
                for k in z.namelist()
                if k.startswith("model_pool_mcp/") and not k.endswith("/")
            },
            "Package",
        )
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            info = verify_artifacts(name)
            require(
                info["status"] == "ok"
                and info["revision"] == old["pins"][name] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "consumer": CONSUMER,
        "engine": engine,
        "network": network(),
        "wheel": digest(wheel),
        "installation": digest(install),
        "inputs": seal(groups()),
        "prior": digest(prior.PLAN),
        "reference": digest(reference),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "alignment_trace.py",
                "alignment_trace_score.py",
                "delivery.py",
                "horizon_trial.py",
            )
        },
        "jobs": JOBS,
        "seconds_per_block": TIME,
        "design": "Same files, views, methods, order, model revisions and limits as units. Three isolated resident sessions. Two known quantities views per block, plus separate accounting controls. No new population. No retries. Verify critical and step-budget refusal before each measured call, revoked grants after each view. Repeat original boundary controls via ask PT/EN and CLI.",
        "criterion": "Exact original links, suggestions and refusal reasons. Require every success linked through both inputs and every embedding to its operation and result, with original line offsets and model revisions. Refusals must carry charged steps and no positive evidence. Report changed cases and trace coverage separately. No historical credit or promotion.",
    }


def order(item, j):
    arms = (
        prior.ARMS
        if item["name"] != "accounting"
        else ["record_review", "record_review.guard"]
    )
    for u, (view, cols) in enumerate(
        list(item["views"].items())[:: 1 if j % 2 == 0 else -1]
    ):
        n = (2 * j + u) % len(arms)
        yield view, cols, arms[n:] + arms[:n]


def proof(out, cols, arm):
    # The original evaluator checks the returned text against each line before
    # discarding it. Retain only positions and structural metadata.
    row = prior.extract(out, cols, arm)
    return {
        "status": out["status"],
        "row": row,
        "failure": out.get("failure_trace"),
        "steps": out["execution"]["steps_used"],
        "ids": out.get("result_evidence", {}),
        "operations": [
            [x["capability"], x["evidence_id"]] for x in out.get("operations", [])
        ],
        "nodes": [
            {
                **{
                    k: x[k]
                    for k in ("id", "capability", "depends_on", "source", "location")
                },
                "model": x["provenance"].get("model"),
                "revision": x["provenance"].get("revision"),
            }
            for x in out.get("evidence", [])
        ],
    }


def private(out, home, refs):
    payload = json.dumps(out)
    require(all(x not in payload for x in [str(home), *refs]), "Private grant")


async def denied(s, req, code, home, refs):
    out = await call(s, "analyze", {"request": req})
    private(out, home, refs)
    ex = out["execution"]
    charged = ["align"] if code == "step_budget" else []
    require(
        out.get("error", {}).get("code") == out["failure_trace"]["code"] == code
        and not any(
            out.get(k) for k in ("result", "operations", "evidence", "result_evidence")
        )
        and out["failure_trace"]["charged_steps"] == charged
        and out["failure_trace"]["worker_attempts"] == 0
        and ex["steps_used"] == len(charged)
        and ex["models_loaded"] == ex["generative_calls"] == 0,
        "Denial",
    )
    return code


async def request(s, home, refs, cols, arm, parity):
    args = {**prior.config(arm), "file_refs": refs}
    req = {"capabilities": ["align"], **args}
    pre = await call(s, "preview", {"request": req})
    private(pre, home, refs)
    steps = pre["planning"]["cost_review"]["required_steps"]
    require(
        pre["status"] == "preview" and not pre["execution"]["steps"] and steps > 1,
        "Preview",
    )
    denials = []
    for extra, code in [
        ({"risk": "critical"}, "independent_verification_unavailable"),
        ({"max_steps": steps - 1}, "step_budget"),
    ]:
        denials.append(
            await denied(
                s, {**req, "policy": {**args["policy"], **extra}}, code, home, refs
            )
        )
    start = time.monotonic()
    out = await call(s, "analyze", {"request": req})
    seconds = time.monotonic() - start
    private(out, home, refs)
    main = proof(out, cols, arm)
    others = []
    if parity:
        for text in [*bitext.PROMPTS, None]:
            other = (
                await call(
                    s,
                    "ask",
                    {**args, "instruction": text, "presentation": "diagnostic"},
                )
                if text
                else await asyncio.to_thread(bitext.cli, req)
            )
            private(other, home, refs)
            require(other.get("result") == out.get("result"), "Parity")
            others.append(proof(other, cols, arm))
    return {
        "main": main,
        "others": others,
        "seconds": seconds,
        "denials": denials,
        "required": steps,
    }


async def collect(part):
    config = read(PLAN)
    hashes = {}
    with bitext.store(bitext.ENCODERS) as home:
        require(
            fingerprint() == config["engine"] and network() == config["network"],
            "Engine",
        )
        async with server() as (s, version):
            for j, item in enumerate(groups()):
                if j % JOBS != part:
                    continue
                start = time.monotonic()
                cases = {}
                async with asyncio.timeout(TIME):
                    for view, cols, arms in order(item, j):
                        refs = []
                        rows = {}
                        try:
                            for i, col in enumerate(cols):
                                path = home / f"{i}.txt"
                                path.write_text("\n".join(col))
                                refs.append(grant(path, ttl=TIME)["file_ref"])
                            for arm in arms:
                                parity = (
                                    item["i"] == 0
                                    and view == "clean"
                                    and arm == prior.ARMS[1]
                                )
                                rows[arm] = await request(
                                    s, home, refs, cols, arm, parity
                                )
                                print(
                                    j,
                                    view,
                                    arm,
                                    round(time.monotonic() - start, 2),
                                    flush=True,
                                )
                        finally:
                            for token in refs:
                                revoke(token)
                        denied_after = await denied(
                            s,
                            {
                                "capabilities": ["align"],
                                **prior.config(arms[0]),
                                "file_refs": refs,
                            },
                            "invalid_reference",
                            home,
                            refs,
                        )
                        cases[view] = {
                            "rows": rows,
                            "order": arms,
                            "revoked": denied_after,
                        }
                path = ROOT / f"block-{j}.json"
                save(
                    path,
                    {
                        "protocol": version,
                        "seconds": time.monotonic() - start,
                        "cases": cases,
                    },
                )
                hashes[str(j)] = digest(path)
        require(fingerprint() == config["engine"], "Drift")
    return hashes


def batch(part):
    return asyncio.run(collect(part))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        require(pin() == read(PLAN), "Plan")
        save(ROOT / "started", {"plan": digest(PLAN)})
        with ProcessPoolExecutor(JOBS) as pool:
            hashes = {
                k: v for part in pool.map(batch, range(JOBS)) for k, v in part.items()
            }
        require(pin() == read(PLAN) and len(hashes) == len(groups()), "Coverage")
        save(DONE, {"plan": digest(PLAN), "hashes": hashes})
    else:
        raise SystemExit("pin | run")
