"""Partial identification of source usefulness with incomplete image judgments."""

import json
from collections import Counter

import peer_passages_score as peer
import title_retrieval as study
from check import HERE, digest, require
from faquad_score import times
from passage_score import LEX, leaders
from title_retrieval import BASE, PLAN, WORK

from model_pool_mcp.qualification import seal


def labels(queries, images):
    judgments = {q: {} for q in queries}
    for line in (BASE / "qrels.txt").read_text().splitlines():
        if not line.strip():
            continue
        key, zero, image, score = line.split()
        require(
            key in judgments
            and zero == "0"
            and image in images
            and score in ("0", "1"),
            "Invalid annotation",
        )
        require(
            judgments[key].setdefault(image, int(score)) == int(score),
            "Conflicting judgments",
        )
    return judgments


def classify(images, judged):
    require(bool(images), "No linked images")
    values = {judged.get(i) for i in images}
    if 1 in values:
        return "confirmed"
    return "negative" if values == {0} else "unknown"


def bounds(counts):
    n = sum(counts.values())
    confirmed, negative, unknown, withheld = [
        counts.get(k, 0) for k in ("confirmed", "negative", "unknown", "withheld")
    ]
    require(
        n > 0
        and confirmed + negative + unknown + withheld == n
        and min(counts.values()) >= 0,
        "Denominator",
    )
    accepted = n - withheld
    return {
        "confirmed": confirmed,
        "negative": negative,
        "unknown": unknown,
        "withheld": withheld,
        "coverage": accepted / n,
        "precision": [confirmed / accepted, (confirmed + unknown) / accepted]
        if accepted
        else None,
        "cost": {
            str(w): [negative * w + withheld, (negative + unknown) * w + withheld]
            for w in (1, 10, 50)
        },
    }


def summarize(rows):
    methods = {
        name: bounds(Counter(r["choices"][name] for r in rows))
        for name in rows[0]["choices"]
    }
    base = methods[peer.BASE]
    extra = methods[peer.CANDIDATE]
    return {
        "n": len(rows),
        "methods": methods,
        "checks": {
            "precision": bool(extra["precision"] and extra["precision"][0] >= 0.98),
            "coverage": extra["coverage"] > base["coverage"],
            "cost": extra["cost"]["10"][1] < base["cost"]["10"][1],
        },
        "with_confirmed_link": sum(r["linked"] for r in rows),
        "with_confirmed_in_pool": sum(r["possible"] for r in rows),
        "escalated": sum(not r["stopped"] for r in rows),
        "engine_costs": times([r["output"] for r in rows]),
    }


def score():
    stamp = json.loads((WORK / "seal").read_text())
    pin = json.loads(PLAN.read_text())
    require(stamp["plan"] == digest(PLAN) and pin == study.plan(), "Plan drift")
    require(
        {p.name for p in WORK.glob("*.json")}
        == set(stamp["files"])
        == {f"{i:02}.json" for i in range(pin["n"])}
        and all(digest(WORK / p) == v for p, v in stamp["files"].items()),
        "Receipt drift",
    )
    queries, titles, _ = study.inventory()
    judged = labels(queries, set().union(*titles.values()))
    splits = {"dev": [], "evaluation": []}
    for i, (split, key, inputs) in enumerate(study.tasks(queries, titles)):
        obs = json.loads((WORK / f"{i:02}.json").read_text())
        require(obs["input"] == seal(inputs), "Input drift")
        stopped = peer.verify_observation(obs, pin)
        row = obs["output"]
        lexical = leaders(row["votes"], [LEX])
        selected = {
            **obs["suggestions"],
            "bm25": lexical[0] if len(lexical) == 1 else None,
        }
        statuses = [
            classify(titles[title], judged[key]) for title in inputs["passages"]
        ]
        choices = {
            name: statuses[i] if i is not None else "withheld"
            for name, i in selected.items()
        }
        splits[split].append(
            {
                "stopped": stopped,
                "choices": choices,
                "linked": any(judged[key].values()),
                "possible": "confirmed" in statuses,
                "output": row,
            }
        )
    return {
        "plan": digest(PLAN),
        "scorer": digest(HERE / "title_retrieval_score.py"),
        "receipts": digest(WORK / "seal"),
        "cost_helper": digest(HERE / "faquad_score.py"),
        "wall": stamp["wall"],
        "judgments": sum(map(len, judged.values())),
        "queries_judged": sum(bool(v) for v in judged.values()),
        "splits": {k: summarize(rows) for k, rows in splits.items()},
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
