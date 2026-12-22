"""Transfer the optional support cutoff to new SQuAD questions. No textual receipts."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import passage_trial as trial
import peer_passages as peers
import route_matrix as routes
import squad_context as corpus
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

WORK = corpus.BASE / "support"
PLAN = HERE / "support-plan.json"
JOBS = 3
LIMIT = 2


def select():
    path = corpus.BASE / "dev.json"
    require(digest(path) == corpus.SHA, "SQuAD drift")
    seen = set(corpus.sample())
    choices = {}
    texts = set()
    for doc in corpus.read(path)["data"]:
        available = {}
        for p in doc["paragraphs"]:
            text = p["context"].strip()
            texts.add(text)
            for q in p["qas"]:
                key = seal(q["id"])
                if key not in seen:
                    available[key] = q["question"].strip()
        key = min(available)
        choices[key] = available[key]
    require(len(choices) == 48 and not seen & choices.keys(), "Overlap")
    return choices, sorted(texts, key=seal)


def tasks():
    queries, pool = select()
    items = []
    for key, q in sorted(queries.items()):
        scores = lexical(q, pool)
        rank = sorted(range(len(pool)), key=lambda i: -scores[i])
        order = sorted(rank[:8], key=lambda i: seal([key, pool[i]]))
        inputs = {
            "query": q,
            "passages": [pool[i] for i in order],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        require(q not in inputs["passages"], "Unexpected literal")
        items.append((key, inputs))
    return items


def plan():
    verify()
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "isolation": network(),
        "engine": engine,
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
                sys.version,
            ]
        ),
        "source": corpus.SOURCE,
        "sha256": corpus.SHA,
        "license": "CC BY-SA 4.0, SQuAD v1.1 by Rajpurkar et al.",
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/support_trial.py",
                "benchmarks/passage_trial.py",
                "benchmarks/peer_passages.py",
                "benchmarks/route_matrix.py",
                "benchmarks/bitext.py",
                "benchmarks/check.py",
                "benchmarks/horizon_trial.py",
                "benchmarks/disconnected_trial.py",
                "benchmarks/paired.py",
                "benchmarks/passage_score.py",
                "benchmarks/peer_passages_score.py",
                "benchmarks/squad_context.py",
                "benchmarks/entity_validation.py",
                "examples/peer_review.py",
                "examples/passage_review.py",
            )
        },
        "development": {
            k: digest(HERE / f"results/{k}.json") for k in ("faquad", "peer-passages")
        },
        "previous": digest(corpus.PLAN),
        "partition": seal(tasks()),
        "pool": len(select()[1]),
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "jobs": JOBS,
        "n": 48,
        "case_seconds": 1200,
        "policy": trial.POLICY,
        "prompts": routes.PROMPTS,
        "limit": LIMIT,
        "selection": "Exclude all previous 48 question IDs. Next smallest hash per article over the 48 SQuAD 1.1 dev articles. Select eight passages by BM25 across the complete dev index with digest ties, then shuffle by question and text digest. Do not insert the reference.",
        "execution": "Three private offline stdio servers. Rotate adaptive and support limit two by question index. Discover and preview. Run analyze on both, plus CLI and diagnostic ask PT and EN on the bounded arm for every question. No retries.",
        "primary": "Compare top-two lexical support with unbounded peer confirmation on the same initial ranking. Require observed precision at least 98%, lower loss at ten per wrong choice and one per abstention, and fewer loads. Withhold on ties. A proposed source on a retrieval miss is wrong. Report coverage.",
        "secondary": "Compare lexical confirmation, BM25 ranks, E5 ranks, adaptive unique, supported, unanimous, and always withhold on the same adaptive ballots. Loss at one and fifty. Paired gain over 48 documents. Check every vote, status, route, load count, evidence, budget and transport response. No labels before sealing predictions.",
        "scope": "New questions from previously seen articles. External shortlist. Diagnostic only, neither official reading comprehension nor independent qualification. No promotion.",
    }


def observe(out, req, home):
    usage = out["execution"]
    require(
        not usage["generative_calls"]
        and usage["steps_used"] == 1 + usage["models_loaded"] <= 3
        and all(k not in json.dumps(out) for k in (str(home), str(HERE.parent))),
        "Usage",
    )
    if out["status"] == "ok":
        row = routes.observation(out, req, home)
        result = out["result"]
        require(
            result["support"] == out["evidence"][-1]["provenance"]["support"]
            and result["method"] == "corroborated_primary"
            and len(row["top"]) == 1,
            "Support trace",
        )
        decision = result["support"]
        votes = [
            h["ranks"] for h in sorted(result["ranking"], key=lambda h: h["index"])
        ]
        top = row["top"][0]
        skipped = row["skipped"]
    else:
        errors = out.get("errors", out.get("issues"))
        require(
            out["status"] == "abstain"
            and out["error"]["code"] == "insufficient_evidence"
            and len(errors) == 1
            and out["failure_trace"]["worker_attempts"] == usage["models_loaded"]
            and not any(
                out.get(k)
                for k in ("result", "operations", "evidence", "result_evidence")
            ),
            "Unsafe refusal",
        )
        decision = errors[0]["support"]
        skipped = errors[0]["skipped"]
        votes = []
        top = None
    require(decision["lexical_limit"] == LIMIT, "Limit")
    return {
        "answer": seal(out.get("result") or {}),
        "decision": decision["decision"],
        "skipped": skipped,
        "loads": usage["models_loaded"],
        "votes": votes,
        "top": top,
    }


async def limited(session, home, inputs):
    args = {
        "inputs": {**inputs, "retrieval_support_limit": LIMIT},
        "policy": trial.POLICY,
    }
    req = {"language": "en", "capabilities": ["rerank"], **args}
    pre = await call(session, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and not pre["execution"]["models_loaded"]
        and not pre["execution"]["steps_used"]
        and pre["planning"]["retrieval_support_limit"] == LIMIT,
        "Preview",
    )
    checks = {}
    first = None
    for name in ("analyze", "pt", "en", "cli"):
        t = time.monotonic()
        if name == "analyze":
            out = await call(session, "analyze", {"request": req})
        elif name == "cli":
            out = await asyncio.to_thread(routes.transport.cli, req)
        else:
            out = await call(
                session,
                "ask",
                {
                    "instruction": routes.PROMPTS[int(name == "en")],
                    "presentation": "diagnostic",
                    **args,
                },
            )
        seconds = time.monotonic() - t
        row = observe(out, req, home)
        peak = out["execution"]["peak_tree_rss_kib"]
        require(
            seconds <= trial.POLICY["max_seconds"]
            and 0 <= peak <= trial.POLICY["max_mib"] * 1024,
            "Limits",
        )
        if first is None:
            first = row
        require(row == first, "Transport drift")
        checks[name] = {
            "seconds": seconds,
            "peak": peak,
            "loads": row["loads"],
            "receipt": seal(row),
        }
    return {
        "output": first,
        "checks": checks,
        "preview": pre["planning"]["retrieval_selection"],
    }


async def shard(items, engine):
    with bitext.store(bitext.ENCODERS) as home:
        require(fingerprint() == engine, "Engine")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "retrieval_support_limit" in caps["contracts"]["rerank"], "Discovery"
            )
            for i, (key, x) in items:
                start = time.monotonic()
                data = {}
                for name in (
                    ("adaptive", "bounded") if i % 2 == 0 else ("bounded", "adaptive")
                ):
                    if name == "bounded":
                        data[name] = await limited(session, home, x)
                    else:
                        obs = await trial.predict(session, home, "eng", x, "adaptive")
                        data[name] = {"output": obs, "suggestions": peers.choices(obs)}
                seconds = time.monotonic() - start
                require(seconds <= 1200, "Deadline")
                save(
                    WORK / f"{i:02}.json",
                    {"input": seal(x), "key": key, **data, "seconds": seconds},
                )
                print(i, round(seconds, 2), file=sys.stderr, flush=True)


def worker(*args):
    asyncio.run(shard(*args))


def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    items = list(enumerate(tasks()))
    WORK.mkdir()
    t = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        jobs = [pool.submit(worker, items[j::JOBS], pin["engine"]) for j in range(JOBS)]
        for job in jobs:
            job.result()
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == pin["n"] and plan() == pin, "Coverage")
    save(
        WORK / "seal",
        {"plan": digest(PLAN), "files": files, "wall": time.monotonic() - t},
    )
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
        print(digest(PLAN))
    else:
        require(sys.argv[1:] == ["run"], "Choose pin or run")
        run()
