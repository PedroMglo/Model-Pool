"""Audit private receipts once sealed. Publish only per-language aggregate counts."""

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median

from check import digest, require
from registry_reference import grade
from registry_trial import (
    COUNT,
    PLAN,
    POLICY,
    PROMPTS,
    WORK,
    inventory,
    plan,
    read,
    seal,
)


def cell(samples):
    times = sorted(x[1] for x in samples)
    require(
        len(times) == COUNT and 0 < times[0] <= times[-1] <= POLICY["max_seconds"],
        "Deadline",
    )
    results = Counter(x[0] for x in samples)
    ok = results["correct"]
    accepted = len(times) - results["error"] - results["refused"]
    rss = max(x[2] for x in samples)
    require(0 < rss <= POLICY["max_mib"] * 1024, "Memory")
    return {
        "cases": len(times),
        "status": dict(results),
        "accepted": accepted,
        "verified": accepted,
        "precision": ok / accepted if accepted else None,
        "coverage": accepted / len(times),
        "seconds": sum(times),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max": times[-1],
        "peak_kib": rss,
    }


def score(folder):
    receipt = read(folder / "seal.json")
    cases = inventory()
    pin = plan(cases)
    require(pin == read(PLAN) and receipt["plan"] == digest(PLAN), "Frozen inputs")
    stats = {}
    for src, groups in cases.items():
        path = folder / (src + ".jsonl")
        require(receipt["records"][src] == digest(path), "Raw receipt")
        events = Counter((folder / src / "events").read_text().splitlines())
        require(
            receipt["events"][src] == dict(events)
            and set(events) == {"worker", "server", "started"}
            and events["server"] == 1
            and events["started"] == 1 + events["worker"],
            "Events",
        )
        raw = path.read_text().splitlines()
        expected = [
            (i, lang)
            for i in range(COUNT)
            for lang in (("pt", "en") if i % 2 == 0 else ("en", "pt"))
        ]
        by_lang = {lang: [] for lang in PROMPTS}
        calls = 0
        for line, (i, lang) in zip(raw, expected, strict=True):
            doc = json.loads(line)
            group = groups[i]
            request = {
                "instruction": PROMPTS[lang][i % 4],
                "inputs": {"values": [v for _, v in group]},
                "presentation": "diagnostic",
                "policy": POLICY,
            }
            require(
                (doc["index"], doc["lang"], doc["request"]) == (i, lang, seal(request)),
                "Mismatch",
            )
            answer = doc["answer"]
            status = grade(doc["preview"], answer, group, lang)
            calls += len(answer["execution"]["steps"])
            by_lang[lang].append(
                (status, doc["seconds"], answer["execution"]["peak_tree_rss_kib"])
            )
        require(calls == events["worker"], "Worker count")
        stats[src] = {lang: cell(rows) for lang, rows in by_lang.items()}
    return receipt | {
        "scorer": digest(Path(__file__)),
        "evaluation": stats,
        "promotion": False,
    }


if __name__ == "__main__":
    require(re.fullmatch(r"run-[0-9]+", sys.argv[1]), "Run name")
    print(json.dumps(score(WORK / sys.argv[1]), indent=2, sort_keys=True))
