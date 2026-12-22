"""Audit paired MASSIVE blocks and publish only aggregate diagnostic counts."""

import json
import math
from statistics import median

import topic_trial as t
from check import HERE, digest, require

from examples.paired_claims import candidate
from model_pool_mcp.qualification import seal

POLICIES = ("direct", "e5", "direct_guard", "e5_guard", "entailment_guard", "team")
LIMITS = {
    "direct_guard": (0.8, 0.01),
    "e5_guard": (-2, 0.01),
    "entailment_guard": (0.8, 0.01),
}
PLAN_SHA = "d6fdd338d72d5d91ac3f99848a94d7ceefff576fb80f94e81e9f8c6205140b21"


def ranking(scores, low):
    require(
        len(scores) == 4
        and all(
            type(v) in (float, int) and math.isfinite(v) and low <= v <= 1.00001
            for v in scores
        ),
        "Invalid scores",
    )
    a, b = sorted(range(4), key=lambda j: -scores[j])[:2]
    return a, scores[a], scores[a] - scores[b]


def decide(row, labels):
    direct = row["direct"]
    team = row["team"]
    pairs = row["pairs"]
    require(
        len(direct) == len(team) == t.BLOCK and len(pairs) == 4 * t.BLOCK,
        "Broken coverage",
    )
    for j, (d, recommendation) in enumerate(zip(direct, team, strict=True)):
        entailment = []
        for k, r in enumerate(pairs[j * 4 : j * 4 + 4]):
            candidate({"index": k, "scores": r, "relation": max(r, key=r.get)}, k)
            pos, neg = r["entailment"], r["contradiction"]
            ratio = pos / (pos + neg) if pos + neg else 0
            require(abs(ratio - d[k]) <= 1e-5, "Direct score differs from pair")
            entailment.append(pos)
        raw = {
            "direct": ranking(d, 0),
            "e5": ranking(recommendation["scores"], -1.00001),
            "entailment": ranking(entailment, 0),
        }
        top, _, gap = raw["e5"]
        chosen = top if gap >= 0.01 and entailment[top] >= 0.8 else None
        require(
            recommendation["index"] == j
            and recommendation["proposed"] == labels[top]
            and abs(recommendation["support"] - entailment[top]) <= 1e-5
            and recommendation["status"]
            == ("review" if chosen is not None else "abstain")
            and recommendation["suggestion"]
            == (labels[top] if chosen is not None else None),
            "Candidate differs from full check",
        )
        answers = {"direct": raw["direct"][0], "e5": top, "team": chosen}
        for name, (limit, margin) in LIMITS.items():
            idx, score, delta = raw[name.removesuffix("_guard")]
            answers[name] = idx if score >= limit and delta >= margin else None
        yield answers, raw


def counts(truth, answers):
    retained = [i for i, a in enumerate(answers) if a is not None]
    correct = sum(truth[i] == answers[i] for i in retained)
    missing = sum(truth[i] is None for i in retained)
    supported = sum(v is not None for v in truth)
    return {
        "accepted": len(retained),
        "correct": correct,
        "missing_accepted": missing,
        "wrong_supported": len(retained) - missing - correct,
        "precision": correct / len(retained) if retained else None,
        "coverage": len(retained) / len(truth),
        "supported_recall": correct / supported,
    }


def score(truth, rows):
    require(len(rows) == len(truth) == 48 and truth.count(None) == 16, "Population")
    metrics = {name: counts(truth, [a[name] for a, _ in rows]) for name in POLICIES}
    volume = metrics["team"]["accepted"]
    equal = {}
    for source in ("direct", "e5", "entailment"):
        for feature, column in (("score", 1), ("gap", 2)):
            ordered = sorted(
                range(len(rows)), key=lambda i: -rows[i][1][source][column]
            )
            output = [None] * len(rows)
            for i in ordered[:volume]:
                output[i] = rows[i][1][source][0]
            equal[source + "_" + feature] = counts(truth, output)
    return {"methods": metrics, "matched": equal}


def costs(blocks):
    result = {}
    expected = [["classify", 1]] * 12 + [
        ["embed", 1],
        ["embed", 1],
        ["verify_claim", 12],
        ["verify_claim", 48],
    ]
    require(len(blocks) == 4, "Incomplete blocks")
    for block in blocks:
        require([v[:2] for v in block] == expected, "Call or step mismatch")
        require(
            all(
                0 < seconds <= 60 and 0 < peak <= 3072 * 1024
                for _, _, seconds, peak in block
            ),
            "Call limits",
        )
    for cap, start, end in (
        ("direct", 0, 12),
        ("e5", 12, 14),
        ("team", 12, 15),
        ("entailment", 15, 16),
    ):
        calls = [r for b in blocks for r in b[start:end]]
        elapsed = [r[2] for r in calls]
        totals = [sum(r[2] for r in b[start:end]) for b in blocks]
        require(
            max(totals) <= 240
            and max(sum(r[1] for r in b[start:end]) for b in blocks) <= 48,
            "Block limits",
        )
        result[cap] = {
            "calls": len(calls),
            "steps": sum(r[1] for r in calls),
            "seconds": sum(elapsed),
            "peak_kib": max(r[3] for r in calls),
            "max_block_seconds": max(totals),
            "p50_call": median(elapsed),
            "p95_call": sorted(elapsed)[math.ceil(0.95 * len(elapsed)) - 1],
        }
    return result


def main():
    raw, groups = t.inventory()
    require(
        digest(t.PLAN) == PLAN_SHA
        and t.freeze(groups) == json.loads(t.PLAN.read_bytes()),
        "Frozen plan",
    )
    report = {
        "plan": PLAN_SHA,
        "scorer": digest(HERE / "topic_score.py"),
        "promotion": False,
        "blocks": {},
        "panels": {},
    }
    for group, ids in groups.items():
        options = t.GROUPS[group]
        categories = [item[0] for item in options[:4]]
        for lang in t.m.LOCALES:
            truth = []
            for key in ids:
                scenario = raw[lang][key]["scenario"]
                truth.append(
                    categories.index(scenario) if scenario in categories else None
                )
            labels = [item[1 + (lang == "en")] for item in options[:4]]
            rows = []
            times = []
            for n in range(0, len(ids), t.BLOCK):
                path = t.WORK / f"{group}-{lang}-{n}.json"
                row = json.loads(path.read_bytes())
                require(
                    row["plan"] == PLAN_SHA
                    and row["version"] == "2025-11-25"
                    and row["block"] == seal([group, lang, ids[n : n + t.BLOCK]]),
                    "Wrong block",
                )
                report["blocks"][path.name] = digest(path)
                rows.extend(decide(row, labels))
                times.append(row["costs"])
            report["panels"][f"{group}-{lang}"] = score(truth, rows) | {
                "costs": costs(times)
            }
    return report


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, sort_keys=True))
