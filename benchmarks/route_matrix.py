"""Single-mission availability, budget, provenance and refusal checks for 0.6."""

import asyncio
import json
import os
import sys
import time

import bitext
import entity_validation as transport
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

PLAN = HERE / "route-matrix-plan.json"
A, B = bitext.ENCODERS
PROMPTS = ["Ordena as passagens por relevância", "Sort the excerpts by relevance"]
LIMITS = {"max_steps": 3, "max_mib": 3500, "max_threads": 1, "max_seconds": 60}
MODES = {
    "both": ([A, B], True, {}),
    "one": ([A, B], True, {"max_steps": 2}),
    "native": ([A, B], True, {"max_steps": 1}),
    "memory": ([A, B], True, {"max_mib": 256}),
    "exclude": ([A, B], True, {"exclude_models": [A]}),
    "operation": ([A, B], True, {"exclude": ["embed"]}),
    "critical": ([A, B], True, {"risk": "critical"}),
    "quality": ([A, B], True, {"minimum_quality": "qualified"}),
    "research_off": ([A, B], False, {}),
    "absent": ([B], True, {}),
    "neither": ([], True, {}),
    "literal_control": ([A, B], True, {}),
}


def cases():
    pt, en = bitext.read("tatoeba")
    order = sorted(range(len(pt)), key=lambda i: seal(["route", i]))
    for j in range(len(pt) - 7):
        i = order[j]
        dst = sorted(order[j : j + 8], key=lambda k: seal(["destination", k]))
        if all(
            not any(lexical(q[i], [p[k] for k in dst])) for q, p in ((pt, en), (en, pt))
        ):
            return {
                lang: (
                    {
                        "query": q[i],
                        "passages": [p[k] for k in dst],
                        "retrieval_mode": "cooperative",
                    },
                    dst.index(i),
                )
                for lang, q, p in (("pt", pt, en), ("en", en, pt))
            }
    raise ValueError("No matching control")


def plan():
    verify()
    with bitext.store([A, B]):
        for name in (A, B):
            record = verify_artifacts(name)
            require(
                record["status"] == "ok" and record["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "isolation": network(),
        "engine": engine,
        "source": bitext.SOURCES["tatoeba"],
        "partition": seal(cases()),
        "sampling": "First hash-ordered set of eight with zero lexical overlap in both directions. Deterministic destination order. Same query per direction. Replace the correct target by the query only in the literal control.",
        "files": {
            k: digest(HERE / k)
            for k in (
                "route_matrix.py",
                "check.py",
                "disconnected_trial.py",
                "bitext.py",
                "retrieval_diagnostic.py",
                "horizon_trial.py",
                "entity_validation.py",
            )
        },
        "models": {k: bitext.PINS[k] for k in (A, B)},
        "instructions": PROMPTS,
        "variants": {
            k: {"installed": names, "research": flag, "policy": {**LIMITS, **settings}}
            for k, (names, flag, settings) in MODES.items()
        },
        "case_seconds": 1200,
        "scope": "Two bilingual diagnostic queries from an already used source, not a population estimate. All conditions via preview, analyze, CLI and diagnostic ask PT and EN. No qualification.",
    }


def observation(out, req, home):
    ex = out["execution"]
    require(
        not ex["generative_calls"]
        and ex["steps_used"] <= req["policy"]["max_steps"]
        and all(s not in json.dumps(out) for s in (str(home), str(HERE.parent))),
        "Policy",
    )
    evidence = out.get("evidence", [])
    result = out.get("result") or {}
    status = out["status"]
    error = out.get("error", {}).get("code")
    providers = []
    issues = out.get("errors", out.get("issues", []))
    skipped = next((i["skipped"] for i in issues if "skipped" in i), {})
    if status == "ok":
        ranking = result["ranking"]
        require(
            sorted(h["index"] for h in ranking) == list(range(8))
            and all(
                h["text"] == req["inputs"]["passages"][h["index"]] for h in ranking
            ),
            "Permutation",
        )
        *sources, final = evidence
        ids = [s["id"] for s in sources]
        require(
            final["capability"] == "rerank"
            and final["depends_on"] == ids
            and set(out["result_evidence"]["rerank"]) == set(ids + [final["id"]]),
            "Trace",
        )
        for src in sources:
            p = src["provenance"]
            name = p["model"]
            require(
                src["capability"] == "embed"
                and not src["depends_on"]
                and p["revision"] == bitext.PINS[name]
                and p["representation_id"] == result["representations"][name],
                "Identity",
            )
            providers.append(name)
        require(
            len(set(result["representations"].values())) == len(providers)
            and providers == [k for k in result["participants"] if k in (A, B)],
            "Space",
        )
        skipped = result["skipped"]
    else:
        require(
            not result
            and not evidence
            and not out.get("result_evidence")
            and out["failure_trace"]["code"] == error,
            "Refusal",
        )
    require(ex["models_loaded"] == len(providers), "Unaccounted model")
    return {
        "status": status,
        "code": error,
        "models": providers,
        "steps": ex["steps_used"],
        "skipped": skipped,
        "answer": seal(result),
        "top": result.get("tied_first", []),
        "selection": out.get("planning", out.get("plan", {})).get(
            "retrieval_selection"
        ),
    }


async def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    tasks = cases()
    totals = dict.fromkeys(tasks, 0.0)
    rows = []
    for mode, spec in pin["variants"].items():
        with bitext.store(spec["installed"]) as home:
            os.environ["MODEL_POOL_MINILM_RESEARCH"] = str(int(spec["research"]))
            engine = fingerprint()
            async with server() as (session, _):
                caps = await call(session, "capabilities", {})
                require(
                    "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                    "Discovery",
                )
                for lang, (inputs, gold) in tasks.items():
                    if mode == "literal_control":
                        inputs = {**inputs, "passages": list(inputs["passages"])}
                        inputs["passages"][gold] = inputs["query"]
                    args = {"inputs": inputs, "policy": spec["policy"]}
                    req = {**args, "language": lang, "capabilities": ["rerank"]}
                    t = time.monotonic()
                    preview = await call(session, "preview", {"request": req})
                    require(
                        preview["execution"]["models_loaded"] == 0
                        and not preview["execution"]["steps_used"],
                        "Preview",
                    )
                    planning = preview.get("planning", {})
                    nodes = planning.get("graph", [])
                    before = time.monotonic()
                    replies = [await call(session, "analyze", {"request": req})]
                    elapsed = time.monotonic() - before
                    for prompt in PROMPTS:
                        replies.append(
                            await call(
                                session,
                                "ask",
                                {
                                    "instruction": prompt,
                                    "presentation": "diagnostic",
                                    **args,
                                },
                            )
                        )
                    replies.append(await asyncio.to_thread(transport.cli, req))
                    comparisons = [observation(r, req, home) for r in replies]
                    duration = time.monotonic() - t
                    totals[lang] += duration
                    require(
                        totals[lang] <= pin["case_seconds"]
                        and elapsed <= spec["policy"]["max_seconds"],
                        "Deadline",
                    )
                    rows.append(
                        {
                            "mode": mode,
                            "direction": lang,
                            "engine": engine,
                            "input": seal(inputs),
                            "plan": {
                                n["id"]: n.get("unavailable", "available")
                                for n in nodes
                                if n["capability"] == "embed"
                            },
                            "selection": planning.get("retrieval_selection"),
                            "remaining": planning.get("cost_review", {}).get(
                                "remaining_steps"
                            ),
                            "preview": preview["status"],
                            "seconds": elapsed,
                            "total": duration,
                            "peak": max(
                                r["execution"].get("peak_tree_rss_kib") or 0
                                for r in replies
                            ),
                            "correct_first": comparisons[0]["top"] == [gold],
                            "responses": comparisons,
                        }
                    )
                    print(mode, lang, file=sys.stderr, flush=True)
    require(plan() == pin, "Final drift")
    return {"plan": digest(PLAN), "rows": rows, "totals": totals}


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        print(json.dumps(asyncio.run(run()), sort_keys=True, allow_nan=False, indent=2))
