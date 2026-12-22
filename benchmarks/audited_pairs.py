"""Audit model selection, limits and provenance on held-out bilingual requests."""

import asyncio
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import choice_transfer as prior
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import VERSION, connect
from squad_context import read

from model_pool_mcp.qualification import seal

ROOT = prior.ROOT.parent / "auditedpair"
WORK = ROOT / "predictions"
PLAN = HERE / "audited-pairs-plan.json"
APPS = ["dpkg", "remmina", "rhythmbox"]
VIEWS = {"complete": 80, "partial": 64}
OBS = HERE / "observation"
ARMS = prior.ARMS
JOBS = 4
PARITY = ("assignment", "e5-small-centered")
DENIALS = (
    ({"exclude_models": bitext.ENCODERS}, "model_excluded"),
    ({"risk": "critical"}, "independent_verification_unavailable"),
    ({"max_steps": 1}, "step_budget"),
)


def inventory():
    with patch.multiple(
        prior.prior,
        ROOT=ROOT,
        APPS=APPS,
        VIEWS=VIEWS,
        PRIOR=(*prior.PRIOR, (prior.PLAN, prior.ROOT / "inputs")),
    ):
        return prior.prior.inventory()


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "pair-audit", "Consumer")
    ref = read(prior.PLAN)
    prior.check_install(prior.WHEEL, ref["wheel"])
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = bitext.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == ref["models"][name],
                "Weights",
            )
        engine = bitext.fingerprint()
        with patch.dict(os.environ, MODEL_POOL_CONSUMER=ref["consumer"]):
            require(bitext.fingerprint() == ref["engine"], "Engine")
    sources, _, cases = inventory()
    require(len(cases) == 12 and len(sources) == 3, "Population")
    files = set(ref["programs"]) | {
        "audited_pairs.py",
        "choice_transfer.py",
        "choice-transfer-plan.json",
        "isolation_probe.py",
        "observation/sitecustomize.py",
        "squad_context.py",
    }
    return {
        "protocol": LOCK,
        "consumer": "pair-audit",
        "engine": engine,
        "models": ref["models"],
        "wheel": ref["wheel"],
        "network": network(),
        "sources": sources,
        "partition": seal(cases),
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
        "programs": {k: digest(HERE / k) for k in sorted(files)},
        "jobs": JOBS,
        "arms": ARMS,
        "views": VIEWS,
        "policy": bitext.POLICY,
        "case_seconds": prior.LIMIT,
        "requests": {name: prior.config(name) for name in ARMS},
        "prompts": bitext.PROMPTS,
        "denials": [list(x) for x in DENIALS],
        "parity": list(PARITY),
        "design": "New installed catalogs excluding both languages from 42 studies' applications. 160 English messages per app. Two 80-row blocks with shuffled Portuguese candidates. One complete evaluation and one paired diagnostic replacing 16 correct targets by unrelated targets in each block. No tuning or retry. Rotate methods. Ask PT on first block, EN on second. Count selection per request and alignment precision per accepted link. Preview and deny exclusions, insufficient steps and critical risk on every method. Compare analyze and CLI for assignment and centered E5 on block zero. Jaccard reference outside MCP.",
        "criterion": "Compare assignment against all eight fixed model alternatives and lexical Jaccard. Primary loss per source (10 times wrong plus withheld available) on complete lists. Require strictly lower loss than every control, >=98% precision, >=50% coverage, loss <=0.50 per source and full audits on each application and its diagnostic. Offline select and stress separately with these limits. No promotion or change to installed models.",
        "limits": "Short EN to PT catalogs. Two routing decisions per origin, method and view. Network namespace plus Python event observer, offline worker flags, pinned weights before and after. No native syscall tracing. Leakage checks cover refs, paths, private markers on wire and stderr, not all possible disclosures. Peak is worker-tree only. Concurrent jobs may affect timing.",
    }


def events(path, servers, cli, workers):
    counts = Counter(path.read_text().splitlines())
    require(
        counts
        == Counter(
            started=servers + cli + workers, server=servers, cli=cli, worker=workers
        ),
        "Unexpected or missing interpreter or network events",
    )
    return dict(counts)


def private_check(data, private):
    require(all(x not in data for x in private), "Private marker disclosed")


def trace(out, names):
    evidence = out["evidence"]
    ids = {e["id"]: e for e in evidence}
    require(len(ids) == len(evidence) == 3 + len(names) * 2, "Evidence population")
    seen = set()
    roots = {}
    embedded = []
    for e in evidence:
        require(set(e["depends_on"]) <= seen, "Broken dependency")
        seen.add(e["id"])
        if e["capability"] == "text":
            require(e["source"] in (0, 1) and not e["depends_on"], "Text origin")
            roots[e["source"]] = e["id"]
        if e["capability"] == "embed":
            source = e["source"]
            p = e["provenance"]
            require(
                source in roots
                and roots[source] in e["depends_on"]
                and p["revision"] == bitext.PINS[p["model"]],
                "Embedding origin",
            )
            embedded.append((p["model"], source, e["id"]))
    last = evidence[-1]
    require(
        [(k, s) for k, s, _ in embedded] == [(k, s) for k in names for s in (0, 1)]
        and last["capability"] == "align"
        and set(last["depends_on"]) == {i for _, _, i in embedded}
        and set(out["result_evidence"]["align"]) == {last["id"], *last["depends_on"]},
        "Incomplete ancestry",
    )
    return seal(evidence)


def validate(out, pre, arm, left, right, lang):
    mode = prior.config(arm)["inputs"]["alignment_mode"]
    names = [
        name
        for name in bitext.ENCODERS
        if name not in prior.config(arm)["policy"].get("exclude_models", [])
    ]
    plan = out["plan"]
    require(
        plan["steps"] == ["align"]
        and plan["language"] == lang
        and plan["alignment_mode"] == mode
        and plan["generation"] == "disabled"
        and plan["threads"] <= bitext.POLICY["max_threads"],
        "Wrong plan",
    )
    if mode == "centered":
        detail = pre["planning"]["cost_review"]["alignment"]["centering"]
        row = prior.prior.checked(out, names[0], mode, left, right, detail)
    else:
        row = prior.belebele.validate(out, left, right, arm, names)
    require(
        not row.get("error") and bool(row["links"]) != bool(row.get("abstention")),
        "Empty response",
    )
    if row["links"]:
        proof = trace(out, names[: row["loads"] // 2])
    else:
        proof = seal(out["failure_trace"])
    return {
        k: v
        for k, v in row.items()
        if k in {"links", "loads", "steps", "peak", "abstention"}
    } | {"trace": proof, "language": lang}


def cli(req, settings, private):
    proc = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        env={**os.environ, **settings},
        capture_output=True,
        text=True,
        input=json.dumps(req),
        timeout=125,
        check=False,
    )
    private_check(proc.stdout + proc.stderr, private)
    out = json.loads(proc.stdout)
    require(proc.returncode == int(out["status"] == "abstain"), "CLI exit")
    return out


async def measure(client, refs, arm, left, right, block, settings, private, parity):
    args = {"file_refs": refs, **prior.config(arm)}
    req = {"capabilities": ["align"], **args}
    pre = await client.tool("preview", request=req)
    graph = pre["planning"]["graph"]
    names = [
        k for k in bitext.ENCODERS if k not in args["policy"].get("exclude_models", [])
    ]
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and not pre["execution"]["models_loaded"]
        and not pre["execution"]["generative_calls"]
        and [s["provider"]["id"] for s in graph if s["capability"] == "embed"]
        == [k for k in names for _ in range(2)]
        and pre["planning"]["alignment_mode"] == args["inputs"]["alignment_mode"],
        "Preview",
    )
    charges = []
    for policy, code in DENIALS:
        reply = await client.tool(
            "analyze", request={**req, "policy": {**args["policy"], **policy}}
        )
        ex = reply["execution"]
        failure = reply["failure_trace"]
        charged = [] if "risk" in policy else ["align"]
        if code == "model_excluded" and len(names) == 1:
            charged.extend(["embed"] * ((len(left) + 15) // 16))
        require(
            reply.get("error", {}).get("code") == code
            and failure["code"] == code
            and not reply.get("result")
            and not ex["steps"]
            and ex["models_loaded"] == ex["generative_calls"] == 0
            and failure["charged_steps"] == charged
            and failure["worker_attempts"] == int("embed" in charged)
            and ex["steps_used"] == len(charged) <= failure["step_limit"],
            "Denial " + code,
        )
        charges.append(ex["steps_used"])
    begin = time.monotonic()
    out = await client.tool(
        "ask", instruction=bitext.PROMPTS[block], presentation="diagnostic", **args
    )
    seconds = time.monotonic() - begin
    require(seconds <= bitext.POLICY["max_seconds"], "Timeout")
    row = validate(out, pre, arm, left, right, ("pt", "en")[block])
    if parity:
        for other in (
            await client.tool("analyze", request=req),
            await asyncio.to_thread(cli, req, settings, private),
        ):
            require(
                all(other.get(k) == out.get(k) for k in ("status", "result", "error"))
                and all(
                    other["execution"][k] == out["execution"][k]
                    for k in ("models_loaded", "steps_used", "generative_calls")
                ),
                "Parity",
            )
    return row | {
        "denied_steps": charges,
        "seconds": seconds,
        "denials": len(DENIALS),
        "parity": 2 if parity else 0,
    }


async def batch(home, folder, left, right, idx, block, arms, parity):
    log = folder / f"{idx}.events"
    stderr = folder / f"{idx}.stderr"
    options = {"PYTHONPATH": str(OBS), "MODEL_POOL_TEST_EVENTS": str(log)}
    private = [str(home), str(HERE.parent), "pair_audit_marker_4f86"]
    (home / private[-1]).write_text("private")
    refs = []
    outputs = {"lexical": {"links": bitext.lexical(left, right)}}
    launch = asyncio.create_subprocess_exec
    with stderr.open("xb") as err:

        async def redirect(*args, **kwargs):
            return await launch(*args, **kwargs, stderr=err)

        with patch.object(asyncio, "create_subprocess_exec", redirect):
            try:
                for side, col in enumerate((left, right)):
                    path = home / f"pair_audit_marker_4f86_{side}.txt"
                    path.write_text("\n".join(col))
                    refs.append(bitext.grant(path, ttl=prior.LIMIT)["file_ref"])
                private.extend(refs)
                async with connect(options, private) as client:
                    offset = idx % len(arms)
                    for arm in arms[offset:] + arms[:offset]:
                        outputs[arm] = await measure(
                            client,
                            refs,
                            arm,
                            left,
                            right,
                            block,
                            options,
                            private,
                            arm in parity,
                        )
                        print(idx, arm, round(outputs[arm]["seconds"], 2), flush=True)
                require(client.process.returncode == 0, "Server exit")
            finally:
                for ref in refs:
                    bitext.revoke(ref)
    private_check(stderr.read_text(), private)
    total = sum(outputs[k]["loads"] * (1 + outputs[k]["parity"]) for k in arms)
    return {
        "outputs": outputs,
        "observed": events(log, 1, len(parity), total),
        "stderr": digest(stderr),
        "events": digest(log),
        "protocol": VERSION,
    }


async def execute(indexes):
    pinning = read(PLAN)
    _, rows, cases = inventory()
    for i in indexes:
        app, block, _, a, b = cases[i]
        start = time.monotonic()
        left, right = ([rows[app][k][s] for k in keys] for s, keys in enumerate((a, b)))
        with (
            bitext.store(bitext.ENCODERS) as home,
            patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
        ):
            require(
                bitext.fingerprint() == pinning["engine"]
                and network() == pinning["network"],
                "Environment",
            )
            data = await batch(
                home, WORK, left, right, i, block, ARMS, PARITY if not block else ()
            )
        seconds = time.monotonic() - start
        require(seconds <= prior.LIMIT, "Case budget")
        save(WORK / f"{i}.json", data | {"case": seal(cases[i]), "seconds": seconds})


def worker(indexes):
    asyncio.run(execute(indexes))


def run():
    fixed = read(PLAN)
    require(fixed == pin(), "Drift")
    WORK.mkdir(mode=0o700)
    indexes = list(range(12))
    start = time.monotonic()
    with ProcessPoolExecutor(JOBS) as pool:
        list(pool.map(worker, [indexes[i::JOBS] for i in range(JOBS)]))
    require(fixed == pin(), "Drift")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "seconds": time.monotonic() - start,
            "files": [digest(WORK / f"{i}.json") for i in indexes],
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit(2)
