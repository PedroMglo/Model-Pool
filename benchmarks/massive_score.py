"""Evaluate the two sealed MASSIVE runs without issuing any requests."""

import json
import math
import statistics
from collections import defaultdict

from check import digest, require
from massive import (
    BASE,
    CAPS,
    ENCODERS,
    LOCALES,
    NLI,
    OPTIONS,
    PINS,
    PLAN,
    freeze,
    inventory,
)
from paired import interval, paired


def best(scores):
    if scores is None:
        return None
    peak = max(scores)
    return scores.index(peak) if scores.count(peak) == 1 else None


def proposals(row, a, b):
    intent, topic = (row[cap][0] for cap in CAPS)
    e5, mini = best(a), best(b)
    mean = best([(x + y) / 2 for x, y in zip(a, b, strict=True)]) if a and b else None
    both = e5 if e5 == mini else None
    return {
        "intent": intent,
        "topic": topic,
        "e5": e5,
        "mini": mini,
        "mean": mean,
        "agree": both,
        "intent_e5": intent if e5 == intent else None,
        "intent_mini": intent if mini == intent else None,
        "unanimous": intent if both == intent else None,
    }


def summarize(triples):
    accepted = [(k, int(v == y), 1) for k, y, v in triples if v is not None]
    correct = sum(ok for _, ok, _ in accepted)
    return {
        "cases": len(triples),
        "accepted": len(accepted),
        "correct": correct,
        "precision": correct / len(accepted) if accepted else None,
        "precision_interval": interval(accepted),
        "coverage": len(accepted) / len(triples),
        "outside_accepted": sum(y is None and v is not None for _, y, v in triples),
        "in_scope_recall": correct / sum(y is not None for _, y, v in triples),
    }


def costs(calls):
    times = [m["seconds"] for m in calls]
    audits = [m["audit"] for m in calls if "audit" in m]
    return {
        "calls": len(calls),
        "seconds": sum(times),
        "first": times[0],
        "p50": statistics.median(times),
        "p95": sorted(times)[math.ceil(0.95 * len(times)) - 1],
        "steady_p50": statistics.median(times[1:]),
        "peak": max(m["peak"] for m in calls),
        "traced": sum(m["traced"] for m in calls),
        "selected": sum(m["selected"] for m in calls),
        "loads": sum(m["loads"] for m in calls),
        "failures": sum(m["status"] != "ok" for m in calls),
        "audits": len(audits),
        "ask": sum(a for a, b in audits),
        "cli": sum(b for a, b in audits),
    }


def score(lang, data, pin):
    directory = BASE / lang
    receipt = json.loads((directory / "seal").read_text())
    require(
        receipt["plan"] == digest(PLAN)
        and len(receipt["hashes"]) == 3 * math.ceil(len(data) / 16),
        "Seal",
    )
    methods = defaultdict(list)
    calls = defaultdict(list)
    elapsed = []
    for i in range(0, len(data), 16):
        blocks = []
        for name in PINS:
            path = directory / f"{name}-{i}.json"
            require(digest(path) == receipt["hashes"][path.name], "Predictions")
            block = json.loads(path.read_text())
            blocks.append(block)
            if name != NLI:
                calls[name].extend(block["calls"])
        duration = sum(b["elapsed"] for b in blocks)
        require(duration < pin["case_seconds"], "Case budget")
        elapsed.append(duration)
        for ref, row, a, b in zip(
            data[i : i + 16], *(group["rows"] for group in blocks), strict=True
        ):
            for cap in CAPS:
                calls[cap].append(row[cap][1])
            expected = (
                list(OPTIONS).index(ref["intent"]) if ref["intent"] in OPTIONS else None
            )
            for key, answer in proposals(row, a, b).items():
                methods[key].append((ref["worker_id"], expected, answer))
    comparisons = {}
    for candidate in ("mean", "agree", "unanimous"):
        for control in ("e5", "mini", "intent"):
            comparisons[candidate + "-" + control] = paired(
                [
                    (k, int(y is not None and x == y), int(y is not None and v == y))
                    for (k, y, x), (_, _, v) in zip(
                        methods[control], methods[candidate], strict=True
                    )
                ]
            )
    usage = {k: costs(v) for k, v in calls.items()}
    require(set(usage) == set(CAPS + ENCODERS), "Costs")
    return {
        "seal": digest(directory / "seal"),
        "max_case": max(elapsed),
        "worker_groups": len({r["worker_id"] for r in data}),
        "outside": sum(y is None for _, y, _ in methods["intent"]),
        "costs": usage,
        "methods": {k: summarize(rows) for k, rows in methods.items()},
        "correct_per_case_delta": comparisons,
    }


if __name__ == "__main__":
    pin = json.loads(PLAN.read_text())
    data = inventory()
    require(pin == freeze(data), "Protocol changed")
    result = {lang: score(lang, data[lang], pin) for lang in LOCALES}
    print(json.dumps({"receipt": pin, "results": result}, indent=2, allow_nan=False))
