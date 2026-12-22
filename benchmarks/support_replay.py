"""Exploratory cutoff analysis from frozen votes. No new inference or timings."""

import json
from collections import Counter

import faquad
import faquad_score
import peer_passages as peers
import peer_passages_score as peer
import support_score as test
import title_retrieval as titles
import title_retrieval_score as photos
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.qualification import seal

RESULTS = HERE / "results"


def saved(study, result):
    parent = RESULTS / f"{result}.json"
    record = json.loads(parent.read_text())
    path = study.WORK / "seal"
    stamp = json.loads(path.read_text())
    pin = json.loads(study.PLAN.read_text())
    require(
        digest(path) == record.get("receipts", record.get("seal"))
        and digest(study.PLAN) == stamp["plan"] == record["plan"]
        and all(digest(study.WORK / k) == v for k, v in stamp["files"].items()),
        "Parent drift",
    )
    return pin, record


def item(path, x):
    row = json.loads(path.read_text())
    require(row["input"] == seal(x), "Input drift")
    return row


def replay(rows):
    results = {}
    for limit in (1, 2, 8):
        choices = Counter()
        reasons = Counter()
        loads = 0
        for obs, truth in rows:
            votes = obs["votes"]
            i, calls, reason, _ = test.predict(votes, limit)
            require(calls <= len(obs["models"]), "Unobserved call")
            if limit == 1:
                require(i == peers.choices(obs)[peer.BASE], "Baseline")
            choices[truth[i] if i is not None else "withheld"] += 1
            reasons[reason] += 1
            loads += calls
        results[str(limit)] = {
            **photos.bounds(choices),
            "loads": loads,
            "reasons": dict(reasons),
        }
    return {
        "n": len(rows),
        "current_loads": sum(len(r["models"]) for r, _ in rows),
        "limits": results,
    }


def exact(obs, gold):
    return obs, ["confirmed" if i == gold else "negative" for i in range(8)]


def score():
    verify()
    offline = network()
    results = {}
    pin, report = saved(peers, "peer-passages")
    tasks = peers.tasks()
    require(seal(tasks) == pin["partition"], "Belebele drift")
    for lang, items in tasks.items():
        rows = []
        for i, (_, x, gold) in enumerate(items):
            obs = item(peers.WORK / f"{lang}-{i:03}.json", x)
            peer.verify_observation(obs, pin)
            rows.append(exact(obs["output"], gold))
        results[lang] = replay(rows)
        require(
            results[lang]["current_loads"] == report["results"][lang]["cost"]["loads"],
            "Loads",
        )
    pin, report = saved(faquad, "faquad")
    tasks = faquad.tasks()
    require(seal(tasks) == pin["partition"], "FaQuAD drift")
    golds = faquad_score.labels()
    rows = []
    for i, (key, x) in enumerate(tasks):
        obs = item(faquad.WORK / f"{i:02}.json", x)
        adaptive = obs["replies"]["adaptive"]
        peer.verify_observation(
            {
                "output": adaptive,
                "seconds": obs["seconds"],
                "suggestions": obs["suggestions"],
            },
            pin,
        )
        ref = golds[key][1]
        rows.append(
            exact(adaptive, x["passages"].index(ref) if ref in x["passages"] else None)
        )
    results["faquad"] = replay(rows)
    require(
        results["faquad"]["current_loads"]
        == report["engine_costs"]["adaptive"]["loads"],
        "Loads",
    )
    pin, report = saved(titles, "title-retrieval")
    queries, index, _ = titles.inventory()
    tasks = titles.tasks(queries, index)
    require(
        seal(tasks) == pin["partition"]
        and digest(titles.BASE / "qrels.txt") == pin["files"]["qrels.txt"],
        "Title drift",
    )
    judgments = photos.labels(queries, set().union(*index.values()))
    split_rows = {"dev": [], "evaluation": []}
    for i, (split, key, x) in enumerate(tasks):
        obs = item(titles.WORK / f"{i:02}.json", x)
        peer.verify_observation(obs, pin)
        split_rows[split].append(
            (
                obs["output"],
                [photos.classify(index[t], judgments[key]) for t in x["passages"]],
            )
        )
    for split, rows in split_rows.items():
        summary = replay(rows)
        require(
            summary["current_loads"]
            == report["splits"][split]["engine_costs"]["loads"],
            "Loads",
        )
        results[f"titles_{split}"] = summary
    return {
        "protocol": LOCK,
        "isolation": offline,
        "files": {
            k: digest(HERE / k)
            for k in (
                "support_replay.py",
                "support_score.py",
                "faquad_score.py",
                "title_retrieval_score.py",
                "peer_passages_score.py",
                "results/peer-passages.json",
                "results/faquad.json",
                "results/title-retrieval.json",
            )
        },
        "results": results,
        "promotion": False,
        "scope": "Post hoc. Only votes available in existing receipts. Eight still requires positive lexical support. Projected model calls, no measured timing. Partial title annotations give ranges.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
