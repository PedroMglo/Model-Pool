"""Aggregate bilingual transfer after sealing all private predictions."""

import re
from collections import Counter, defaultdict
from statistics import median

from inference_transfer import (
    HERE,
    LABELS,
    PLAN,
    WORK,
    N,
    digest,
    plan,
    read,
    receipt,
    require,
    rows,
    save,
    seal,
    tasks,
    validate_batch,
)

REPORT = HERE / "results/inference-transfer.json"


def containment(pair):
    def tokens(text):
        return set(re.findall(r"[^\W_]+", text.casefold()))

    hypothesis = tokens(pair["claim"])
    return (
        "entailment"
        if hypothesis and hypothesis <= tokens(pair["evidence"])
        else "neutral"
    )


def summarize(gold, answers):
    require(len(gold) == len(answers) == N, "Population")
    matrix = Counter(zip(gold, answers, strict=True))
    accepted = sum(a is not None for a in answers)
    right = sum(matrix[x, x] for x in LABELS)
    return {
        "accepted": accepted,
        "correct": right,
        "wrong": accepted - right,
        "precision": right / accepted if accepted else None,
        "coverage": accepted / N,
        "confusion": [[matrix[x, y] for y in [*LABELS, None]] for x in LABELS],
    }


def compare(gold, left, right):
    result = Counter()
    for truth, a, b in zip(gold, left, right, strict=True):
        x = "missing" if a is None else "right" if truth == a else "wrong"
        y = "missing" if b is None else "right" if truth == b else "wrong"
        result[x + "_" + y] += 1
    return dict(result)


def score():
    pin = plan()
    require(
        pin == read(PLAN) and receipt() == read(WORK / "sealed.json"), "Unsealed trial"
    )
    data = rows()
    runs = defaultdict(dict)
    performance = []
    for key, ids, q in tasks(data):
        row = read(WORK / "responses" / (key + ".json"))
        validate_batch(row, key, ids, q)
        lang = q["language"]
        performance.append(row)
        for j, idx in enumerate(ids):
            runs[lang][idx] = None if row["error"] else row["predictions"][j]
    labels = rows(labels=True)
    require(labels["en"] == labels["pt"], "Translation label mismatch")
    ids = sorted(labels["en"])
    gold = [labels["en"][i] for i in ids]
    answers = defaultdict(list)
    answers["constant_neutral"] = ["neutral"] * N
    for i in ids:
        pair = {}
        for lang in ("en", "pt"):
            answers[lang + "_containment"].append(containment(data[lang][i]))
            row = runs[lang][i]
            win = row["relation"] if row else None
            answers[lang].append(win)
            answers[lang + "_98"].append(
                win if row and row["scores"][win] >= 0.98 else None
            )
            pair[lang] = row
        for suffix in ("", "_98"):
            a, b = (answers[lang + suffix][-1] for lang in ("pt", "en"))
            answers["agreement" + suffix].append(a if a == b else None)
        win = None
        if all(pair.values()):
            combined = {k: sum(r["scores"][k] for r in pair.values()) for k in LABELS}
            leaders = [k for k in LABELS if combined[k] == max(combined.values())]
            if len(leaders) == 1:
                win = leaders[0]
        answers["mean"].append(win)
    require(receipt() == read(WORK / "sealed.json"), "Changed outputs")
    cost = {}
    for lang in ("en", "pt"):
        group = [r for r in performance if r["key"].startswith(lang + "-")]
        cost[lang] = {
            "batches": len(group),
            "refusals": sum(bool(r["error"]) for r in group),
            "steps": sum(r["steps"] for r in group),
            "loads": sum(r["loads"] for r in group if r["loads"] is not None),
            "unknown_loads": sum(r["loads"] is None for r in group),
            "total_ms": round(sum(r["ms"] for r in group), 3),
            "first_ms": [r["ms"] for r in group if not r["sequence"]],
            "later_median_ms": median(r["ms"] for r in group if r["sequence"]),
            "rss_kib": max(r["rss_kib"] for r in group),
        }
    return {
        "scope": pin["population"],
        "wheel": pin["installed"],
        "plan": digest(PLAN),
        "seal": seal(read(WORK / "sealed.json")),
        "n": N,
        "languages": pin["languages"],
        "labels": LABELS,
        "columns": [*LABELS, "abstain"],
        "class_counts": dict(Counter(gold)),
        "unique_premises": {
            lang: len({p["evidence"] for p in group.values()})
            for lang, group in data.items()
        },
        "evidence_backed": sum(len(r["predictions"]) for r in performance),
        "cost": cost,
        "scores": {k: summarize(gold, v) for k, v in answers.items()},
        "transitions": {
            a + "_vs_" + b: compare(gold, answers[a], answers[b])
            for a, b in (
                ("en", "pt"),
                ("en", "mean"),
                ("pt", "mean"),
                ("pt", "agreement"),
                ("en", "agreement"),
                ("en_98", "agreement_98"),
                ("pt_98", "agreement_98"),
            )
        },
    }


if __name__ == "__main__":
    report = score()
    if REPORT.exists():
        require(report == read(REPORT), "Score drift")
    else:
        save(REPORT, report)
    for name, row in report["scores"].items():
        print(name, row["correct"], row["accepted"])
