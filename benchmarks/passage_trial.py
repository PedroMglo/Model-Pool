"""Test cooperative stopping on Belebele passage identification, without answer choices."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import belebele
import bitext
import route_matrix as routes
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

PLAN = HERE / "passage-plan.json"
WORK = belebele.BASE / "retrieval"
A, B = bitext.ENCODERS
ARMS = {
    "native": {"exclude": ["embed"]},
    "primary": {"exclude_models": [B]},
    "secondary": {"exclude_models": [A]},
    "adaptive": {},
}
POLICY = {**routes.LIMITS, "max_seconds": 120}
LANG = {"por": "pt", "eng": "en"}
PAIRS = 48


def cases(lang):
    source = belebele.BASE / (lang + ".raw")
    require(digest(source) == belebele.FILES[lang], "Source")
    passages, questions = {}, {}
    for line in source.read_text().splitlines():
        row = json.loads(line)
        group = seal(row["link"])
        key = seal(["passage", group, row["question_number"]])
        text = row["flores_passage"].strip()
        require(
            passages.setdefault(group, text) == text
            and key not in questions
            and row["dialect"] == lang + "_Latn",
            "Input",
        )
        questions[key] = (group, row["question"].strip())
    require(
        len(questions) == 900 and len(passages) == len(set(passages.values())) == 488,
        "Coverage",
    )
    seen = set()
    tasks = []
    for key in sorted(questions):
        group, query = questions[key]
        if group in seen:
            continue
        seen.add(group)
        scores = dict(
            zip(passages, lexical(query, list(passages.values())), strict=True)
        )
        others = sorted(set(passages) - {group}, key=lambda k: (-scores[k], k))
        order = sorted([group, *others[:7]], key=lambda k: seal([key, k]))
        inputs = {
            "query": query,
            "passages": [passages[k] for k in order],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        require(query not in inputs["passages"], "Literal control")
        tasks.append((key, inputs, order.index(group)))
        if len(tasks) == PAIRS:
            break
    return tasks


def plan():
    verify()
    with bitext.store([A, B]):
        for name in (A, B):
            m = verify_artifacts(name)
            require(
                m["status"] == "ok" and m["revision"] == bitext.PINS[name], "Weights"
            )
        engine = fingerprint()
    tasks = {k: cases(k) for k in LANG}
    require(
        [t[0] for t in tasks["por"]] == [t[0] for t in tasks["eng"]], "Paired questions"
    )
    return {
        "protocol": LOCK,
        "engine": engine,
        "network": network(),
        "source": belebele.SOURCE,
        "revision": belebele.REVISION,
        "files": belebele.FILES,
        "license": "CC BY-SA 4.0, Belebele (Bandarkar et al.)",
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "passage_trial.py",
                "route_matrix.py",
                "belebele.py",
                "bitext.py",
                "check.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "retrieval_diagnostic.py",
            )
        },
        "partition": seal(tasks),
        "pairs": PAIRS,
        "selection": "First question per distinct link in hash order. Seven highest BM25 other passages per language among all 488, hash ties. Shuffle all eight by hash. No answer choices or link in request.",
        "models": {k: bitext.PINS[k] for k in (A, B)},
        "policy": POLICY,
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
        "case_seconds": 1200,
        "jobs": 2,
        "arms": ARMS,
        "order": "Rotate native, primary, secondary, adaptive by index plus language offset. One stdio server per language. Same model store and ceilings. No retries.",
        "primary": "Per language, unique top passage hits of adaptive vs three-vote always-on RRF replayed from both single-encoder arms. Count losses, recoveries and saved calls due to consensus. Abstentions, errors and ties fail.",
        "secondary": "Compare native, both single-encoder plus native arms, isolated encoder ranks and two-encoder RRF replay. Reconcile all direct rankings with votes, model identity, preview, timing and memory. No timing claims on replays.",
        "scope": "Diagnostic on previously used questions and FLORES passages. Related translations, automatic hard negatives, one labelled source even if others are relevant. Not official reading comprehension, regional qualification or promotion.",
    }


async def predict(session, home, lang, inputs, arm):
    req = {
        "language": LANG[lang],
        "inputs": inputs,
        "capabilities": ["rerank"],
        "policy": {**POLICY, **ARMS[arm]},
    }
    args = {"request": req}
    preview = await call(session, "preview", args)
    require(
        preview["status"] == "preview"
        and not preview["execution"]["models_loaded"]
        and not preview["execution"]["steps_used"],
        "Planning",
    )
    start = time.monotonic()
    out = await call(session, "analyze", args)
    elapsed = time.monotonic() - start
    row = routes.observation(out, req, home)
    ranking = (out.get("result") or {}).get("ranking", [])
    return {
        **row,
        "preview": preview["planning"]["retrieval_selection"],
        "seconds": elapsed,
        "peak": out["execution"].get("peak_tree_rss_kib"),
        "votes": [h["ranks"] for h in sorted(ranking, key=lambda h: h["index"])],
    }


async def shard(lang, engine):
    with bitext.store([A, B]) as home:
        require(fingerprint() == engine, "Engine")
        async with server() as (session, _):
            for index, (key, inputs, _) in enumerate(cases(lang)):
                start = time.monotonic()
                arms = list(ARMS)
                split = (index + list(LANG).index(lang)) % len(arms)
                replies = {}
                for arm in arms[split:] + arms[:split]:
                    replies[arm] = await predict(session, home, lang, inputs, arm)
                seconds = time.monotonic() - start
                save(
                    WORK / f"{lang}-{index:02}.json",
                    {
                        "key": key,
                        "input": seal(inputs),
                        "replies": replies,
                        "seconds": seconds,
                    },
                )
                print(lang, index, round(seconds, 2), file=sys.stderr, flush=True)


def run_shard(lang, engine):
    asyncio.run(shard(lang, engine))


def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    WORK.mkdir()
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(run_shard, lang, pin["engine"]) for lang in LANG]
        for job in jobs:
            job.result()
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == 2 * PAIRS and plan() == pin, "Final drift")
    save(
        WORK / "seal",
        {"plan": digest(PLAN), "files": files, "wall": time.monotonic() - start},
    )
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
