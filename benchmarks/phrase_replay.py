"""Descriptive replay of the fixed phrase filter on earlier development data."""

from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require
from context_migration import seal
from horizon_trial import save
from transcript_score import RESULT, measure, summarize
from transcript_sources import PLAN, WORK, collect, read
from transcript_trial import cases

from examples.phrase_check import phrase_check
from examples.transcript_review import evidence

REPORT = HERE / "results/phrase-replay.json"


def replay():
    prior = read(RESULT)
    current = HERE / "minds-match-plan.json"
    module = "../examples/phrase_check.py"
    stamp = read(WORK / "sealed.json")
    key = read(WORK / "truth.json")
    require(
        prior["sealed"] == digest(WORK / "sealed.json")
        and prior["plan"] == digest(PLAN) == read(current)["prior"]
        and digest(HERE / module) == read(current)["programs"][module]
        and all(digest(HERE / k) == v for k, v in read(PLAN)["programs"].items())
        and seal(key) == stamp["truth"],
        "Changed source",
    )
    groups, _ = collect()
    aggregate = defaultdict(Counter)
    seen = set()
    for name, left, right, truth in cases(groups):
        lang, _, _, mix = name.split("-")
        cell = lang + "-" + mix
        path = WORK / "predictions" / (name + ".json")
        require(
            name not in seen
            and digest(path) == stamp["predictions"][name]
            and read(path)["input"] == seal([left, right])
            and key[name] == sorted(map(list, truth)),
            "Pairing",
        )
        seen.add(name)
        mutual, _, strong = evidence(left, right)
        base = mutual & strong
        require(
            sorted(map(list, base)) == read(path)["decisions"]["strong"],
            "Old baseline changed",
        )
        candidate = phrase_check(left, right)
        require(candidate <= base, "Unexpected extension")
        aggregate[cell].update(measure(len(left), truth, candidate))
    require(len(seen) == 66 and seen == key.keys(), "Missing source")
    return {
        "protocol": LOCK,
        "scope": "Post hoc development replay on FalAR and AMI. Zero new model calls. No independent confirmation or promotion.",
        "prior": digest(RESULT),
        "match": digest(current),
        "scorer": digest(Path(__file__)),
        "cells": {k: summarize(v) for k, v in aggregate.items()},
    }


if __name__ == "__main__":
    data = replay()
    if REPORT.exists():
        require(read(REPORT) == data, "Replay drift")
    else:
        save(REPORT, data)
    print("Verified", digest(REPORT))
