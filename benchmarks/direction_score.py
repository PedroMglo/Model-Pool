"""Audit request and consumer bindings before scoring the original SNLI direction."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
from statistics import median

import direction_replay as replay
from check import digest, require
from direction_trial import (
    ARMS,
    LABELS,
    LIMITS,
    PLAN,
    WORK,
    N,
    plan,
    read,
    receipt,
    rows,
    tasks,
    trial,
)
from inference_score import containment

from examples.paired_claims import candidate
from model_pool_mcp.qualification import seal

TARGET = "contradiction"


def ratio(a, b):
    return a / b if b else None


def cost(batches):
    return {
        "calls": len(batches),
        "loads": sum(r["loads"] for r in batches),
        "comparisons": sum(r["steps"] for r in batches),
        "summed_ms": round(sum(r["ms"] for r in batches), 3),
        "median_ms": median(r["ms"] for r in batches),
        "max_kib": max(r["rss_kib"] for r in batches),
    }


def dense(data):
    calls = defaultdict(list)
    predictions = {arm: [] for arm in ARMS}
    for key, ids, q in tasks(data):
        arm = key.split("-")[0]
        row = read(WORK / "responses" / (key + ".json"))
        trial.validate_batch(row, key, ids, q)
        require(
            not row["error"] and ids[0] == len(predictions[arm]), "Incomplete dense arm"
        )
        for j, r in enumerate(row["predictions"]):
            candidate(r, j)
        predictions[arm].extend(row["predictions"])
        calls[arm].append(row)
    require(all(len(v) == N for v in predictions.values()), "Incomplete population")
    return predictions, {k: cost(v) for k, v in calls.items()}


def audit_consumer(data, predictions):
    calls = []
    confirmed = []
    for key, ids, q in tasks(data):
        if not key.startswith("forward-"):
            continue
        row = read(replay.OUT / (key + ".json"))
        strong = [i for i in ids if is_flag(predictions["forward"][i])]
        orders = [("forward", ids)]
        if strong:
            orders.append(("reverse", strong))
        require(
            row["ids"] == ids and len(row["calls"]) == len(orders), "Wrong review scope"
        )
        for (arm, positions), record in zip(orders, row["calls"], strict=True):
            batch = [data[i] for i in positions]
            if arm == "reverse":
                batch = [
                    {"claim": p["evidence"], "evidence": p["claim"]} for p in batch
                ]
            expect = q | {
                "inputs": {"claim_pairs": batch},
                "policy": LIMITS | {"max_steps": len(batch)},
            }
            require(
                record["request"] == seal(expect)
                and record["steps"] == len(batch)
                and record["loads"] == 1
                and 0 < record["rss_kib"] <= 3072 * 1024
                and 0 < record["ms"] <= 95000,
                "Adaptive budget or request",
            )
            expected_rows = [
                predictions[arm][i] | {"index": j} for j, i in enumerate(positions)
            ]
            require(
                seal(record["predictions"]) == seal(expected_rows),
                "Predictions changed",
            )
            calls.append(record)
        expected = [i in strong and is_flag(predictions["reverse"][i]) for i in ids]
        require(seal(row["flags"]) == seal(expected), "Consumer flags changed")
        confirmed.extend(expected)
    result = cost(calls)
    require(
        len(confirmed) == N
        and result["comparisons"] == N + sum(map(is_flag, predictions["forward"])),
        "Consumer scope",
    )
    return result | {
        "flags": sum(confirmed),
        "same_as_dense": N,
        "saved_comparisons": 2 * N - result["comparisons"],
    }


def is_flag(r):
    return r["relation"] == TARGET and r["scores"][TARGET] >= 0.98


def classification(gold, answers):
    require(len(gold) == len(answers), "Length")
    matrix = Counter(zip(gold, answers, strict=True))
    accepted = sum(v is not None for v in answers)
    right = sum(matrix[x, x] for x in LABELS)
    return {
        "accepted": accepted,
        "correct": right,
        "wrong": accepted - right,
        "precision": ratio(right, accepted),
        "coverage": ratio(accepted, len(gold)),
        "confusion": [[matrix[x, y] for y in [*LABELS, None]] for x in LABELS],
    }


def alert_scores(alerts, positives, count):
    correct = len(alerts & positives)
    wrong = len(alerts - positives)
    missed = len(positives - alerts)
    return {
        "accepted": len(alerts),
        "correct": correct,
        "wrong": wrong,
        "missed": missed,
        "precision": ratio(correct, len(alerts)),
        "coverage": ratio(len(alerts), count),
        "recall": ratio(correct, len(positives)),
        "loss": 10 * wrong + missed,
    }


def differences(a, b, positives):
    return {"correct": len((a - b) & positives), "wrong": len((a - b) - positives)}


def interval(values):
    if not values:
        return None
    values.sort()
    return [values[int((len(values) - 1) * q)] for q in (0.025, 0.975)]


def clusters(data, ids, alerts, control, positives):
    # Re-sample whole premises. The fixed control set is selected without using gold.
    groups = defaultdict(lambda: [0, 0, 0])
    for i in ids:
        counts = groups[data[i]["evidence"]]
        counts[0] += int(i in alerts)
        counts[1] += int(i in alerts and i in positives)
        counts[2] += (int(i in alerts) - int(i in control)) * (
            -1 if i in positives else 10
        )
    rng = Random(1701)
    values = list(groups.values())
    precisions = []
    losses = []
    for _ in range(2000):
        chosen = rng.choices(values, k=len(values))
        n, right, delta = map(sum, zip(*chosen, strict=True))
        if n:
            precisions.append(right / n)
        losses.append(delta)
    return {
        "distinct_premises": len(values),
        "with_alerts": sum(r[0] > 0 for r in values),
        "precision_p025_p975": interval(precisions),
        "loss_minus_fixed_control_p025_p975": interval(losses),
    }


def compare(data, labels, predictions):
    ids = [i for i, y in enumerate(labels) if y is not None]
    gold = [labels[i] for i in ids]
    positives = {i for i in ids if labels[i] == TARGET}
    forward = predictions["forward"]
    displaced = predictions["displaced"]
    reverse = predictions["reverse"]
    strong = [candidate(r, r["index"]) for r in forward]
    strong_displaced = [candidate(r, r["index"]) for r in displaced]
    controls = {}
    for label in LABELS:
        positions = [i for i in ids if strong[i] == label]
        retained = [i for i in positions if strong_displaced[i] == label]
        controls[label] = {
            "initial": len(positions),
            "retained": len(retained),
            "initially_wrong": sum(labels[i] != label for i in positions),
            "initially_wrong_retained": sum(labels[i] != label for i in retained),
        }
    raw = {i for i in ids if is_flag(forward[i])}
    ranked = sorted(raw, key=lambda i: (-forward[i]["scores"][TARGET], i))
    alerts = {
        "bidirectional": {i for i in raw if is_flag(reverse[i])},
        "displaced_veto": {i for i in raw if not is_flag(displaced[i])},
    }
    comparisons = {}
    for name, selected in alerts.items():
        control = set(ranked[: len(selected)])
        comparisons[name] = {
            "review": alert_scores(selected, positives, len(ids)),
            "matched_volume_forward": alert_scores(control, positives, len(ids)),
            "exclusive_review": differences(selected, control, positives),
            "exclusive_control": differences(control, selected, positives),
            "removed_from_forward": differences(raw, selected, positives),
            "premise_bootstrap": clusters(data, ids, selected, control, positives),
        }
    return {
        "labelled": len(ids),
        "no_consensus": len(labels) - len(ids),
        "true_contradictions": len(positives),
        "three_way": {
            "neutral": classification(gold, ["neutral"] * len(ids)),
            "containment": classification(gold, [containment(data[i]) for i in ids]),
            "unrestricted": classification(gold, [forward[i]["relation"] for i in ids]),
            "threshold": classification(gold, [strong[i] for i in ids]),
        },
        "displaced_persistence": controls,
        "forward_contradiction": alert_scores(raw, positives, len(ids)),
        "comparison": comparisons,
    }


def score():
    require(plan() == read(PLAN), "Plan changed")
    require(
        receipt() == read(WORK / "sealed.json")
        and replay.manifest() == read(WORK / "review-seal.json"),
        "Changed seals",
    )
    data = rows()
    predictions, expenses = dense(data)
    adaptive = audit_consumer(data, predictions)
    labels = rows(labels=True)
    return {
        "scope": "English SNLI validation only. Review signals from a single provider, no automatic or critical acceptance. Displacement and reversal are unlabelled diagnostic transformations.",
        "plan": digest(PLAN),
        "scorer": digest(Path(__file__)),
        "runner": digest(Path(replay.__file__)),
        "dense_seal": digest(WORK / "sealed.json"),
        "review_seal": digest(WORK / "review-seal.json"),
        "costs": expenses,
        "adaptive": adaptive,
        "results": compare(data, labels, predictions),
        "limits": "95% descriptive percentiles, 2000 premise-cluster resamples with seed 1701, fixed matched-volume control. No multiplicity correction. Time summed across concurrent workers. Labels and confusion matrix order follow plan, abstention last.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
