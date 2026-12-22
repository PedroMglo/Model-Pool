"""Cross-domain transfer of EN–PT alignment to parallel test questions."""

import asyncio
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import certainty_trial as guard
import overlap_trial as overlap
from cascade_trial import policy
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli

from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1/belebele"
WORK = BASE / "predictions"
PLAN = HERE / "belebele-plan.json"
SOURCE = "https://huggingface.co/datasets/facebook/belebele"
REVISION = "c8e56b6fb6e58e7000e648ffb8828375ac7c059b"
FILES = {
    "eng": "15af884c2b5994fdc71199e79d553a1864b08ce1b31894aa87f6be925a064a31",
    "por": "da63cd6215d550f0ad3df5562567096e8e7731a04322f90e801c554b1c43b431",
}
VIEWS = ("partial", "complete", "disjoint")
ARMS = list(guard.ARMS)
BLOCKS = 8
JOBS = 4
LIMIT = 2400
PRICE = 10
HELPERS = (
    "belebele_score",
    "check",
    "bitext",
    "cascade_trial",
    "assignment_trial",
    "adaptive_trial",
    "overlap_trial",
    "certainty_trial",
    "olm_review",
    "disconnected_trial",
    "retrieval_diagnostic",
    "paired",
)


def read(path):
    return json.loads(path.read_text())


def inventory():
    data = {}
    groups = defaultdict(list)
    for lang, sha in FILES.items():
        path = BASE / (lang + ".raw")
        require(digest(path) == sha, "Dataset drift")
        rows = {}
        for raw in path.read_text().splitlines():
            item = json.loads(raw)
            group = seal(item["link"])
            key = seal([group, item["question_number"]])
            text = item["question"].strip()
            require(
                item["dialect"] == lang + "_Latn"
                and key not in rows
                and 0 < len(text) <= 900
                and text.splitlines() == [text],
                "Input",
            )
            rows[key] = text
            if lang == "eng":
                groups[group].append(key)
        require(
            len(rows) == len({t.casefold() for t in rows.values()}) == 900,
            "Duplicate",
        )
        data[lang] = rows
    require(
        data["eng"].keys() == data["por"].keys()
        and len(groups) == 488
        and all(len(g) in (1, 2) for g in groups.values()),
        "Pairing",
    )
    blocks = []
    pairs = sorted(k for k in groups if len(groups[k]) == 2)
    single = sorted(k for k in groups if len(groups[k]) == 1)
    for i in range(BLOCKS):
        both = pairs[i::BLOCKS]
        full = [x for k in both + single[i::BLOCKS] for x in groups[k]]
        source, other = zip(*(sorted(groups[k]) for k in both), strict=True)
        shuffled = sorted(range(len(both)), key=lambda j: seal(["remove", both[j]]))
        removed = set(shuffled[: len(both) // 2])
        parts = {
            "complete": (full, full),
            "partial": (
                source,
                [other[j] if j in removed else x for j, x in enumerate(source)],
            ),
            "disjoint": (source, other),
        }
        blocks.append(
            {
                v: (
                    sorted(a, key=lambda x: seal(["left", x])),
                    sorted(b, key=lambda x: seal(["right", x])),
                )
                for v, (a, b) in parts.items()
            }
        )
    return blocks, data


def config(arm):
    mode = "reciprocal" if arm in bitext.ENCODERS else arm
    inputs = {"alignment_mode": mode, "alignment_overflow": "pool"}
    if arm in ("adaptive", "guarded", "margin"):
        inputs.update(alignment_mode="adaptive", alignment_error_cost=PRICE)
        if arm != "adaptive":
            inputs["alignment_guard"] = "margin" if arm == "margin" else "overlap"
    return {"inputs": inputs, "policy": policy(arm)}


def freeze():
    verify()
    blocks, _ = inventory()
    require(os.getenv("MODEL_POOL_CONSUMER") == "parallel-questions", "Consumer")
    pins = {}
    with bitext.store(bitext.ENCODERS):
        for k in bitext.ENCODERS:
            info = verify_artifacts(k)
            require(
                info["status"] == "ok" and info["revision"] == bitext.PINS[k], "Model"
            )
            pins[k] = info["revision"]
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "isolation": network(),
        "engine": engine,
        "adapter": digest(Path(__file__)),
        "helpers": {k + ".py": digest(HERE / (k + ".py")) for k in HELPERS},
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                os.cpu_count(),
            ]
        ),
        "source": SOURCE,
        "revision": REVISION,
        "files": FILES,
        "pins": pins,
        "license": "CC BY-SA 4.0, Belebele test data by Bandarkar et al. Only strip questions. No text redistribution.",
        "partition": seal(blocks),
        "groups": 488,
        "questions": 900,
        "views": {
            v: [
                {"sources": len(b[v][0]), "available": len(set(b[v][0]) & set(b[v][1]))}
                for b in blocks
            ]
            for v in VIEWS
        },
        "jobs": JOBS,
        "case_seconds": LIMIT,
        "price": PRICE,
        "arms": ARMS,
        "configurations": {k: config(k) for k in ARMS if k != "lexical"},
        "selection": {k: selection(PRICE, k) for k in ("overlap", "margin")},
        "prompts": bitext.PROMPTS,
        "scope": "Evaluation-only supplement. All test questions, English to Portuguese, no passage, answer, id or other metadata supplied. Not official reading comprehension. FLORES passages previously seen in bitext are not used. Unknown exposure in training.",
        "design": "8 blocks by round-robin on hashed link stratified by question count. Independent order per side. Complete, partial and disjoint are dependent views of each block. Partial takes one question per doublet by hashed key and replaces half (rounded down by block) of targets by the translation of the OTHER question on the same passage. Disjoint replaces all. No tuning. Shared equal case deadline across all variants. Rotate view and method order.",
        "metrics": "Primary loss on partial = 10 per wrong pair plus one for each source with an available translation but no decision. Compare margin vs guarded, adaptive and each alternative by paired bootstrap of the eight blocks (2000, seed 20261218). Require >=98% precision with decisions in every partial block and zero disjoint links. Also complete and disjoint, overlap, exclusive and common errors, coverage, recall and elapsed seconds. Never pool views or promote.",
        "audit": "Preview, provider denial and analyze all model arms, single exclusions, budget and critical for margin. First complete block for every arm plus first partial and disjoint for margin also ask PT and EN and CLI. Log warm server and fresh workers separately from first call. Lexical reciprocal Jaccard by evaluator. No retries. No scoring until sealed.",
    }


def validate(out, left, right, arm, names):
    if out["status"] not in ("ok", "abstain"):
        require(
            not out.get("result") and not out["execution"]["generative_calls"],
            "Failure",
        )
        return {
            "error": out["error"]["code"],
            "links": [],
            "steps": out["execution"]["steps_used"],
            "peak": out["execution"].get("peak_tree_rss_kib"),
            "loads": out["execution"]["models_loaded"],
        }
    if arm == "margin":
        with patch.object(overlap, "GUARD", guard.POLICY):
            return guard.validate(out, left, right, "guarded", names)
    return overlap.validate(out, left, right, arm, names)


async def measure(client, refs, arm, left, right, audit, private):
    if arm == "lexical":
        start = time.monotonic()
        links = bitext.lexical(left, right)
        return {"links": links, "seconds": time.monotonic() - start}
    args = {"file_refs": refs, **config(arm)}
    names = [arm] if arm in bitext.ENCODERS else bitext.ENCODERS
    req = {"capabilities": ["align"], **args}
    pre = await call(client, "preview", {"request": req})
    plan = pre["planning"]
    steps = [n for n in plan["graph"] if n["capability"] == "embed"]
    need = len(names) * sum((len(x) + 15) // 16 for x in (left, right)) + 1
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and [n["provider"]["id"] for n in steps]
        == [k for k in names for _ in range(2)],
        "Preview",
    )
    denials = [({"exclude_models": bitext.ENCODERS}, "model_excluded")]
    if arm == "margin":
        require(plan["alignment_selection"] == guard.POLICY, "Margin plan")
        denials = [({"exclude_models": [k]}, "model_excluded") for k in names] + [
            ({"max_steps": need - 1}, "step_budget"),
            ({"risk": "critical"}, "independent_verification_unavailable"),
        ]
    for changes, code in denials:
        rejected = await call(
            client,
            "analyze",
            {"request": {**req, "policy": {**bitext.POLICY, **changes}}},
        )
        ex = rejected["execution"]
        require(
            rejected.get("error", {}).get("code") == code
            and not rejected.get("result")
            and ex["models_loaded"] == 0
            and not ex["steps"]
            and not ex["generative_calls"],
            "Denial",
        )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    seconds = time.monotonic() - start
    require(private not in json.dumps(out), "Path disclosure")
    row = validate(out, left, right, arm, names)
    if audit:
        others = [
            await call(
                client, "ask", {**args, "instruction": q, "presentation": "diagnostic"}
            )
            for q in bitext.PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        require(private not in json.dumps(others), "Audit disclosure")
        row["parity"] = [
            v["status"] == out["status"]
            and v.get("result") == out.get("result")
            and v.get("error", {}).get("code") == out.get("error", {}).get("code")
            and all(
                v["execution"].get(k) == out["execution"].get(k)
                for k in ("models_loaded", "steps_used", "generative_calls")
            )
            for v in others
        ]
    return {**row, "controls": len(denials), "planned": need, "seconds": seconds}


async def execute(part):
    pin = read(PLAN)
    groups, rows = inventory()
    with bitext.store(bitext.ENCODERS) as home:
        require(
            fingerprint() == pin["engine"] and network() == pin["isolation"], "Drift"
        )
        async with server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require("alignment_mode" in specs["contracts"]["align"], "Contract")
            cold = True
            for i, b in enumerate(groups):
                if i % JOBS != part:
                    continue
                start = time.monotonic()
                cases = {}
                v = i % len(VIEWS)
                for j, view in enumerate(VIEWS[v:] + VIEWS[:v]):
                    a, c = b[view]
                    left = [rows["eng"][x] for x in a]
                    right = [rows["por"][x] for x in c]
                    refs = []
                    cases[view] = {}
                    try:
                        for k, side in enumerate((left, right)):
                            path = home / f"{k}.txt"
                            path.write_text("\n".join(side))
                            refs.append(grant(path, ttl=LIMIT)["file_ref"])
                        n = (i * len(VIEWS) + j) % len(ARMS)
                        for arm in ARMS[n:] + ARMS[:n]:
                            audit = i == 0 and (view == "complete" or arm == "margin")
                            row = await measure(
                                client, refs, arm, left, right, audit, str(home)
                            )
                            if arm != "lexical":
                                row["cold"] = cold
                                cold = False
                            cases[view][arm] = row
                            print(
                                part,
                                i,
                                view,
                                arm,
                                round(row["seconds"], 2),
                                file=sys.stderr,
                                flush=True,
                            )
                    finally:
                        for token in refs:
                            revoke(token)
                elapsed = time.monotonic() - start
                require(elapsed < LIMIT, "Deadline")
                with (WORK / f"{i}.json").open("x") as f:
                    json.dump(
                        {"protocol": protocol, "cases": cases, "seconds": elapsed},
                        f,
                        allow_nan=False,
                    )
        require(fingerprint() == pin["engine"], "Engine changed")


def job(part):
    asyncio.run(execute(part))


def generate():
    require(read(PLAN) == freeze(), "Plan drift")
    WORK.mkdir()
    with ProcessPoolExecutor(JOBS) as pool:
        list(pool.map(job, range(JOBS)))
    require(read(PLAN) == freeze(), "Drift")
    with (WORK / "seal").open("x") as f:
        json.dump(
            {
                "plan": digest(PLAN),
                "files": {str(i): digest(WORK / f"{i}.json") for i in range(BLOCKS)},
            },
            f,
        )


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        pin = freeze()
        with PLAN.open("x") as f:
            json.dump(pin, f, sort_keys=True, indent=2)
            f.write("\n")
    elif sys.argv[1] == "run":
        generate()
    else:
        raise ValueError("Action")
