"""Measure full-source BM25 confirmation before and after capping the E5 input."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import bitext
import global_trial
import index_trial
import question_history
import reading_stop
import squad_context as s
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical
from model_pool_mcp.search import passages_for_search

PLAN = HERE / "article-cap-plan.json"
ROOT = s.BASE / "cap"
ARMS = ["words", "all", "eight"]
JOBS = 2


def norm(q):
    return " ".join(q.casefold().split())


def selected(labels=False):
    first = {k: v[0] for k, v in s.sample().items()}
    population = reading_stop.population()
    prior = [
        first,
        {k: q for _, k, q, _ in reading_stop.selected(population)},
        index_trial.population("support")[1],
        index_trial.population("squad")[1],
        global_trial.select()[1],
    ]
    seen = {k for batch in prior for k in batch}
    texts = {norm(q) for batch in prior for q in batch.values()}
    truth = reading_stop.population(True) if labels else None
    samples = []
    for group, (lines, queries) in population.items():
        key = min(
            (k for k, q in queries.items() if k not in seen and norm(q) not in texts),
            key=lambda k: seal(["cap", k]),
        )
        seen.add(key)
        texts.add(norm(queries[key]))
        samples.append((key, truth[group][1][key] if labels else (queries[key], lines)))
    require(len(samples) == 48, "Population")
    return samples


def history():
    prior = question_history.history()
    pool = {k for _, qs in reading_stop.population().values() for k in qs}
    screen = s.read(HERE / "results/reading-stop.json")["screen"]
    require(screen["n"] == len(pool) == 10521, "Screen")
    return {k: len(pool.intersection(keys)) for k, (keys, _) in prior.items()} | {
        "cap": len(pool.intersection(dict(selected())))
    }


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
        "package": digest(HERE / "results/offline-candidatecap.json"),
        "prior": digest(HERE / "results/global.json"),
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "source": s.SOURCE,
        "sha256": s.SHA,
        "license": "SQuAD v1.1 by Rajpurkar et al., CC BY-SA 4.0",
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
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "article_cap.py",
                "article_cap_score.py",
                "question_history.py",
                "reading_stop.py",
                "squad_context.py",
                "squad_context_score.py",
                "global_trial.py",
                "index_trial.py",
                "check.py",
                "olm_review.py",
                "bitext.py",
                "disconnected_trial.py",
                "paired.py",
                "horizon_trial.py",
                "results/reading-stop.json",
            )
        },
        "history": history(),
        "partition": seal(selected()),
        "n": 48,
        "jobs": JOBS,
        "policy": s.POLICY,
        "case_seconds": 1100,
        "arms": ARMS,
        "prompts": s.PROMPTS,
        "selection": "One question per SQuAD dev article, least sealed [cap, ID digest] after excluding earlier case IDs and normalized questions in the tracked series. All articles and a lexical screen of questions were previously used. No independent qualification.",
        "execution": "Provide one document grant per case without reference answers. Rotate lexical, E5 with lexical support one, and same E5 capped at eight positive lexical candidates. Analyze each with a preview. Compare capped diagnostic ask PT and EN and CLI on every article. Revoke and check denial. No retries.",
        "primary": "Compare eight to all. Require at least 98% precision among accepted top fragments containing a complete answer span, no lost correct top fragments, no extra wrong suggestions, lower total latency and lower summed E5 candidate counts.",
        "secondary": "Compare lexical-only, full span coverage within three neighbouring fragments, abstentions, loads, steps, peaks, p95 and paired difference in top hits by article. Direct diagnostic, no promotion.",
    }


def expectation(query, lines):
    chunks = passages_for_search([(None, "\n".join(lines))])
    values = lexical(query.strip(), [p["text"] for p in chunks])
    eligible = [
        i for i, v in enumerate(values) if v > 0 and sum(w >= v for w in values) <= 8
    ]
    require(not any(p["text"].strip() == query.strip() for p in chunks), "Literal")
    leader = (
        values.index(max(values))
        if max(values) > 0 and values.count(max(values)) == 1
        else None
    )
    return chunks, eligible, leader


def extract(out, lines, arm, expected):
    chunks, eligible, leader = expected
    ex = out["execution"]
    loads = ex["models_loaded"]
    capped = arm == "eight"
    count = len(eligible) if capped else len(chunks)
    expected_load = int(arm != "words" and leader is not None and count >= 2)
    require(
        not ex["generative_calls"]
        and loads == expected_load
        and ex["steps_used"] == loads + 1,
        "Costs",
    )
    row = {
        "status": out["status"],
        "steps": ex["steps_used"],
        "loads": loads,
        "candidates": len(chunks),
        "encoded": count * loads,
    }
    if row["status"] != "ok":
        errors = out.get("errors", out.get("issues"))
        require(
            row["status"] == "abstain"
            and not any(
                out.get(k)
                for k in ("operations", "evidence", "result", "result_evidence")
            )
            and out["error"]["code"] == "insufficient_evidence",
            "Refusal",
        )
        return {
            **row,
            "reason": errors[0]["support"]["decision"],
            "first": [],
            "context": [],
        }
    result = out["result"]
    first = result["ranking"][0]
    hits = [s.coords(first, lines)]
    ctx = [s.coords(v, lines) for v in result["context"]["passages"]]
    i = first["index"]
    start = max(0, min(i - 1, len(chunks) - 3))
    require(
        result["candidates"] == len(chunks)
        and result["context"]["anchors"] == [i]
        and [c[0] for c in ctx] == list(range(start, start + 3))
        and hits[0] in ctx,
        "Context",
    )
    evidence = out["evidence"]
    require(
        evidence[0]["capability"] == "text"
        and evidence[-1]["capability"] == "retrieval_context"
        and evidence[-2]["id"] in evidence[-1]["depends_on"]
        and evidence[0]["id"] in evidence[-1]["depends_on"]
        and evidence[-1]["id"] in out["result_evidence"]["rerank"],
        "Trace",
    )
    if arm != "words":
        require(
            i == leader
            and result["support"]["decision"] == "bm25"
            and result["tied_first"] == [i],
            "Unconfirmed",
        )
        model = evidence[1]
        prov = model["provenance"]
        location = model["location"]
        require(
            model["capability"] == "embed"
            and model["id"] in evidence[-2]["depends_on"]
            and prov["model"] == "e5-small"
            and prov["revision"] == bitext.PINS["e5-small"]
            and len(location["fragment_counts"]) == count,
            "Voter",
        )
        if capped:
            require(
                result["support"]["candidate_count"] == count
                and location["candidate_indices"] == eligible,
                "Global coordinates",
            )
    elif leader is None:
        return {**row, "reason": "lexical_tie", "first": [], "context": []}
    else:
        require(i == leader, "Lexical")
    return {**row, "reason": "accepted", "first": hits, "context": ctx}


async def request(client, token, lines, query, arm, expected):
    inputs = {
        "query": query,
        "context_size": 3,
        "retrieval_mode": "cooperative",
        "retrieval_overflow": "pool",
    }
    if arm != "words":
        inputs["retrieval_support_limit"] = 1
    if arm == "eight":
        inputs["retrieval_candidate_limit"] = 8
    args = {
        "file_ref": token,
        "inputs": inputs,
        "policy": {**s.POLICY, **({"exclude": ["embed"]} if arm == "words" else {})},
    }
    req = {**args, "language": "en", "capabilities": ["rerank"]}
    pre = await call(client, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and pre["planning"]["retrieval_selection"]["native"] == "pending"
        and pre["planning"].get("retrieval_candidate_limit")
        == inputs.get("retrieval_candidate_limit")
        and token not in json.dumps(pre),
        "Preview",
    )
    checks = {}
    row = None
    for channel in ("analyze", "pt", "en", "cli") if arm == "eight" else ("analyze",):
        t = time.monotonic()
        if channel == "analyze":
            out = await call(client, "analyze", {"request": req})
        elif channel == "cli":
            out = await asyncio.to_thread(s.cli, req)
        else:
            out = await call(
                client,
                "ask",
                {
                    **args,
                    "instruction": s.PROMPTS[int(channel == "en")],
                    "presentation": "diagnostic",
                },
            )
        seconds = time.monotonic() - t
        require(token not in json.dumps(out), "Grant disclosure")
        current = extract(out, lines, arm, expected)
        peak = out["execution"].get("peak_tree_rss_kib") or 0
        if row is None:
            row = current
        require(
            row == current
            and 0 < seconds <= s.POLICY["max_seconds"]
            and 0 <= peak <= s.POLICY["max_mib"] * 1024,
            "Transport or limits",
        )
        checks[channel] = {"receipt": seal(current), "seconds": seconds, "peak": peak}
    return {"output": row, "checks": checks}


async def shard(items, pin):
    with bitext.store(bitext.ENCODERS) as home:
        require(fingerprint() == pin["engine"], "Engine")
        async with server() as (client, _):
            info = await call(client, "capabilities", {})
            require(
                "retrieval_candidate_limit" in info["contracts"]["rerank"], "Discovery"
            )
            for i, (key, (query, lines)) in items:
                start = time.monotonic()
                path = home / "reading.txt"
                path.write_text("\n".join(lines))
                expected = expectation(query, lines)
                token = s.grant(path, ttl=pin["case_seconds"])["file_ref"]
                try:
                    split = i % len(ARMS)
                    results = {
                        a: await request(client, token, lines, query, a, expected)
                        for a in ARMS[split:] + ARMS[:split]
                    }
                finally:
                    s.revoke(token)
                denial = await call(
                    client,
                    "preview",
                    {
                        "request": {
                            "file_ref": token,
                            "capabilities": ["rerank"],
                            "inputs": {"query": query},
                        }
                    },
                )
                require(
                    denial.get("error", {}).get("code") == "invalid_reference"
                    and token not in json.dumps(denial),
                    "Revocation",
                )
                elapsed = time.monotonic() - start
                require(elapsed <= pin["case_seconds"], "Case deadline")
                save(
                    ROOT / f"{i:02}.json",
                    {
                        "input": seal([key, query, lines]),
                        "arms": results,
                        "seconds": elapsed,
                        "revoked": True,
                    },
                )


def worker(*args):
    asyncio.run(shard(*args))


def run():
    pin = plan()
    require(pin == s.read(PLAN), "Plan drift")
    items = list(enumerate(selected()))
    ROOT.mkdir()
    t = time.monotonic()
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        jobs = [pool.submit(worker, items[j::JOBS], pin) for j in range(JOBS)]
        for job in jobs:
            job.result()
    files = {p.name: digest(p) for p in ROOT.glob("*.json")}
    require(len(files) == len(items) and plan() == pin, "Coverage")
    save(
        ROOT / "seal",
        {"plan": digest(PLAN), "files": files, "wall": time.monotonic() - t},
    )
    print(digest(ROOT / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
        print(digest(PLAN))
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
