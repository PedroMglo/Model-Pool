"""Evaluate corroboration on the remaining unseen Belebele passage groups."""

import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import passage_trial as trial
from check import HERE, digest, require, server
from horizon_trial import save
from passage_trial import LANG, A, B, belebele, bitext, lexical, seal

from examples.passage_review import shortlist
from examples.peer_review import preferred_source
from model_pool_mcp.policy import fingerprint

PLAN = HERE / "peer-passages-plan.json"
WORK = belebele.BASE / "peers"


def tasks():
    remaining = None
    corpora = {}
    for lang in LANG:
        seen = {p for _, inputs, _ in trial.cases(lang) for p in inputs["passages"]}
        texts, queries = {}, {}
        for line in (belebele.BASE / f"{lang}.raw").read_text().splitlines():
            row = json.loads(line)
            group = seal(row["link"])
            text = row["flores_passage"].strip()
            if text in seen:
                continue
            texts[group] = text
            key = seal(["peers", group, row["question_number"]])
            queries.setdefault(group, {})[key] = row["question"].strip()
        remaining = set(texts) if remaining is None else remaining & set(texts)
        corpora[lang] = texts, queries
    require(len(remaining) == 192, "Partition size")
    tasks = {}
    for lang, (texts, queries) in corpora.items():
        items = []
        groups = sorted(remaining)
        pool = [texts[g] for g in groups]
        for group in groups:
            key = min(queries[group])
            query = queries[group][key]
            scores = dict(zip(groups, lexical(query, pool), strict=True))
            others = sorted(remaining - {group}, key=lambda k: (-scores[k], k))
            order = sorted([group, *others[:7]], key=lambda k: seal([key, k]))
            inputs = {
                "query": query,
                "passages": [texts[k] for k in order],
                "retrieval_mode": "cooperative",
                "retrieval_overflow": "pool",
            }
            require(query not in inputs["passages"], "Unexpected literal")
            items.append((key, inputs, order.index(group)))
        tasks[lang] = items
    require(
        [k for k, _, _ in tasks["por"]] == [k for k, _, _ in tasks["eng"]], "Pairing"
    )
    return tasks


def plan():
    parent = trial.plan()
    require(parent == json.loads(trial.PLAN.read_text()), "Parent drift")
    return {
        "parent": digest(trial.PLAN),
        "diagnostic": digest(HERE / "results/passage.json"),
        "engine": parent["engine"],
        "policy": parent["policy"],
        "hardware": parent["hardware"],
        "network": parent["network"],
        "case_seconds": parent["case_seconds"],
        "jobs": 2,
        "files": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/peer_passages.py",
                "examples/peer_review.py",
                "examples/passage_review.py",
                "benchmarks/paired.py",
            )
        },
        "partition": seal(tasks()),
        "pairs": 192,
        "selection": "Exclude every link whose passage occurred as candidate, correct or distractor, in either language of the 48-pair diagnostic. All remaining links. One paired question per link by hash, seven BM25 alternatives in the remaining pool.",
        "primary": "Per language compare preferred_supported (E5 first, confirmed by BM25 or MiniLM when called) with preferred_lexical (E5 and BM25). Cost ten per wrong suggestion, one per abstention. Report whether coverage grows, cost decreases and observed precision reaches 98% in each language.",
        "secondary": "Always withhold, E5 alone, adaptive unique, supported and unanimous. Cost one and fifty. Conditional results by actual second calls. Single adaptive request shared across policies. No timing inferred for controls.",
        "scope": "Diagnostic transfer within one corpus on different source links. Earlier alignment used questions. Same-language alternative pools overlap within cohort. Neither independent origins nor verification. No retries or promotion.",
    }


def choices(output):
    votes = output["votes"]
    return {
        **{
            k: shortlist(output["top"], votes, rule=k)
            for k in ("unique", "supported", "unanimous")
        },
        "preferred": preferred_source(votes, A, peers=[]),
        "preferred_lexical": preferred_source(votes, A, peers=["bm25"]),
        "preferred_supported": preferred_source(votes, A, peers=["bm25", B]),
        "withhold": None,
    }


async def predict(lang, items, engine):
    with bitext.store([A, B]) as home:
        require(fingerprint() == engine, "Engine")
        async with server() as (session, _):
            for i, (key, inputs) in enumerate(items):
                start = time.monotonic()
                obs = await trial.predict(session, home, lang, inputs, "adaptive")
                outcomes = choices(obs)
                seconds = time.monotonic() - start
                save(
                    WORK / f"{lang}-{i:03}.json",
                    {
                        "input": seal(inputs),
                        "key": key,
                        "output": obs,
                        "suggestions": outcomes,
                        "seconds": seconds,
                    },
                )
                print(lang, i, round(seconds, 2), file=sys.stderr, flush=True)


def worker(*args):
    asyncio.run(predict(*args))


def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    WORK.mkdir()
    all_tasks = tasks()
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(worker, lang, [(k, x) for k, x, _ in rows], pin["engine"])
            for lang, rows in all_tasks.items()
        ]
        for job in jobs:
            job.result()
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == 2 * pin["pairs"] and plan() == pin, "Coverage")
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
