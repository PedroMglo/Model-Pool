"""Reconcile sealed PT consumer and model outputs with the machine annotations."""

import json
import math
from pathlib import Path

import entity_validation_score as audit
import multinerd_pt as corpus
import multinerd_trial as trial
from check import digest, require
from crossner import measure

from model_pool_mcp.qualification import seal


def slices(rows):
    results = {}
    for label in corpus.LABELS:
        counts = {}
        for key in ("model", "fill", "supported", "dictionary"):
            tp = fp = fn = 0
            for row in rows:
                gold = {s for s in row["gold"] if s[2] == label}
                answer = {s for s in row[key] if s[2] == label}
                tp += len(gold & answer)
                fp += len(answer - gold)
                fn += len(gold - answer)
            counts[key] = measure(tp, fp, fn)
        results[label] = counts
    return results


def verified(pin, stamp):
    require(pin == trial.plan() and stamp["plan"] == digest(trial.PLAN), "Study drift")
    tasks = list(trial.groups())
    require(
        {f"{pos:05d}.json" for pos, _ in tasks} == stamp["files"].keys(),
        "Missing groups",
    )
    chunks = []
    for pos, texts in tasks:
        path = trial.WORK / f"{pos:05d}.json"
        require(digest(path) == stamp["files"][path.name], "Chunk drift")
        c = json.loads(path.read_text())
        (stats,) = c["times"]
        require(
            c["start"] == pos
            and len(c["rows"]) == len(texts)
            and stats["batches"] == math.ceil(len(texts) / 16)
            and stats["controls"] == (3 if pos % (128 * 32) == 0 else 0)
            and 0 < stats["peak"] <= pin["policy"]["max_mib"] * 1024
            and 0 < stats["seconds"] <= pin["policy"]["max_seconds"]
            and 0
            < c["prep"] + c["review"] + stats["seconds"]
            <= c["seconds"]
            <= pin["case_seconds"],
            "Cost or coverage",
        )
        chunks.append(c)
    return chunks


def score():
    pin = json.loads(trial.PLAN.read_text())
    stamp = json.loads((trial.WORK / "seal").read_text())
    chunks = verified(pin, stamp)
    lookup, terms = corpus.prepare()
    past = {t for split in ("train", "val") for t, _ in corpus.examples(split)}
    seen = set()
    fresh = []
    prior = []
    distinct = []
    positions = []
    rows = (r for c in chunks for r in c["rows"])
    for index, (row, (text, truth)) in enumerate(
        zip(rows, corpus.examples("test", labels=True), strict=True)
    ):
        m = {tuple(s) for s in row["model"]}
        require(
            json.loads(json.dumps(trial.combine(text, m, lookup, terms))) == row,
            "Changed decisions",
        )
        item = {k: set(map(tuple, row[k])) for k in audit.METHODS}
        item["groups"] = {k: list(map(tuple, v)) for k, v in row["groups"].items()}
        item["gold"] = set(truth)
        if text in past:
            prior.append(item)
        else:
            fresh.append(item)
            positions.append(index)
            if text not in seen:
                distinct.append(item)
                seen.add(text)
    inventory = json.loads(corpus.SPEC.read_text())["splits"]["test"]
    require(
        len(prior) == inventory["previous"]
        and len(fresh) + len(prior) == inventory["rows"],
        "Split drift",
    )
    stats = audit.costs(chunks)
    stats["charged_preparation_seconds"] = stats.pop("preparation_seconds")
    stats["preparation_seconds"] = sum(c["prep"] for c in chunks[:2])
    require(
        all(c["prep"] == chunks[i % 2]["prep"] for i, c in enumerate(chunks)),
        "Shard drift",
    )
    return {
        "plan": digest(trial.PLAN),
        "seal": digest(trial.WORK / "seal"),
        "scorer": digest(Path(__file__)),
        "partition": seal([pin["files"], positions]),
        "all": audit.evaluate(fresh + prior),
        "unseen": audit.evaluate(fresh),
        "overlap": audit.evaluate(prior),
        "distinct_unseen": audit.evaluate(distinct),
        "labels": slices(fresh),
        "cost": {**stats, "wall": stamp["wall"]},
        "scope": "PT machine annotations. Controls reuse the same local predictions. Timings per analysis include all test rows. No claims about independent article groups.",
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
