"""Verify the frozen R02 development predictions before opening reference spans."""

import json
import math
from pathlib import Path
from statistics import median

import crossner as corpus
import entity_gaps as gaps
import entity_validation as trial
from check import HERE, digest, require

from examples.entity_review import supported_terms
from model_pool_mcp.qualification import seal

METHODS = ("model", "dictionary", "agreement", "joint", "fill", "supported")


def costs(chunks):
    times = [r for c in chunks for r in c["times"]]
    seconds = sorted(t["seconds"] for t in times)
    return {
        "calls": len(times),
        "empty": sum(t["empty"] for t in times),
        "controls": sum(t["controls"] for t in times),
        "batches": sum(t["batches"] for t in times),
        "p50": median(seconds),
        "p95": seconds[math.ceil(0.95 * len(times)) - 1],
        "max": seconds[-1],
        "peak_kib": max(t["peak"] for t in times),
        "analyze_seconds": math.fsum(seconds),
        "preparation_seconds": math.fsum(c["prep"] for c in chunks),
        "review_seconds": math.fsum(c["review"] for c in chunks),
        "case_max": max(c["seconds"] for c in chunks),
    }


def verified_chunks(pin, stamp):
    require(
        stamp["plan"] == digest(trial.PLAN)
        and pin["rules"] == digest(gaps.PLAN)
        and json.loads(gaps.PLAN.read_text()) == gaps.plan()
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and digest(HERE / "check.py") == pin["parent"]["transport"]
        and corpus.inventory() == json.loads(corpus.INVENTORY.read_text())
        and all(
            digest(corpus.DATA / f"{d}-dev.txt") == v["sha256"]
            for d, v in pin["data"].items()
        ),
        "Source or strategy drift",
    )
    chunks = []
    tasks = list(trial.tasks(pin))
    require(
        {f"{d}-{i:04d}.json" for d, i, _ in tasks} == stamp["files"].keys(), "Coverage"
    )
    for domain, start, texts in tasks:
        p = trial.WORK / f"{domain}-{start:04d}.json"
        require(digest(p) == stamp["files"][p.name], "Observation drift")
        c = json.loads(p.read_text())
        require(
            c["domain"] == domain
            and c["start"] == start
            and len(c["rows"]) == len(texts)
            and len(c["times"]) == math.ceil(len(corpus.training(domain)[0]) / 16)
            and 0
            < c["prep"] + c["review"] + sum(t["seconds"] for t in c["times"])
            <= c["seconds"]
            <= pin["case_seconds"],
            "Case",
        )
        for t in c["times"]:
            require(
                t["batches"] == math.ceil(len(texts) / 16)
                and t["controls"] == (0 if start else 3)
                and 0 < t["peak"] <= pin["policy"]["max_mib"] * 1024
                and 0 < t["seconds"] <= pin["policy"]["max_seconds"],
                "Resources",
            )
        chunks.append(c)
    return chunks


def verify_row(row, text, terms, vocab):
    m = {tuple(s) for s in row["model"]}
    d = set(corpus.dictionary(text, vocab))
    j = d | {s for s in m if all(s[1] <= a or s[0] >= b for a, b, _ in d)}
    selections, groups = gaps.decisions(text, m, d, terms)
    expected = {"model": m, "dictionary": d, "joint": j, **selections}
    require(
        all(
            [list(s) for s in sorted(values)] == row[k]
            for k, values in expected.items()
        )
        and {k: [list(s) for s in v] for k, v in groups.items()} == row["groups"],
        "Decision drift",
    )
    return {**expected, "groups": groups}


def evaluate(rows):
    result = gaps.summarize(rows)
    for key in METHODS:
        gained = lost = 0
        for r in rows:
            if not r["gold"]:
                continue
            correct = r["gold"] == r[key]
            baseline = r["gold"] == r["model"]
            gained += correct and not baseline
            lost += baseline and not correct
        result[key].update(gained_exact=gained, lost_exact=lost)
        require(
            result[key]["exact"] == result["model"]["exact"] + gained - lost,
            "Exact reconciliation",
        )
    return result


def score():
    stamp = json.loads((trial.WORK / "seal").read_text())
    pin = json.loads(trial.PLAN.read_text())
    chunks = verified_chunks(pin, stamp)
    previous = {
        t
        for d in corpus.DOMAINS
        for split in ("train", "test")
        for t, _ in corpus.examples(d, split)
    }
    old = []
    fresh = []
    seen = set()
    distinct = []
    domains = {}
    for d in corpus.DOMAINS:
        _, vocab = corpus.training(d)
        terms = supported_terms(
            (t, corpus.dictionary(t, vocab), gold)
            for t, gold in corpus.examples(d, "train", labels=True)
        )
        parts = [c for c in chunks if c["domain"] == d]
        rows = [r for c in parts for r in c["rows"]]
        new = []
        positions = []
        for index, (row, (text, truth)) in enumerate(
            zip(rows, corpus.examples(d, "dev", labels=True), strict=True)
        ):
            item = verify_row(row, text, terms, vocab)
            item["gold"] = set(truth)
            if text in previous:
                old.append(item)
            else:
                new.append(item)
                positions.append(index)
                if text not in seen:
                    distinct.append(item)
                    seen.add(text)
        fresh.extend(new)
        domains[d] = {
            **evaluate(new),
            "cost": costs(parts),
            "partition": seal([pin["data"][d], positions]),
        }
    return {
        "plan": digest(trial.PLAN),
        "seal": digest(trial.WORK / "seal"),
        "scorer": digest(Path(__file__)),
        "domains": domains,
        "unseen": evaluate(fresh),
        "distinct_unseen": evaluate(distinct),
        "overlap": evaluate(old),
        "all": evaluate(fresh + old),
        "cost": {**costs(chunks), "wall": stamp["wall"]},
        "scope": "Grouped calls. Costs include prior sentences. Only analyze timed separately. Preparation and review shared by the simulated consumer strategies. No independent origin.",
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
