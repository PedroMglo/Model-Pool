"""Reproduce the joint score from already verified packets before marginal analysis."""

import json
from pathlib import Path

import cqa_savings
import cqa_score
from additional_records import duplicate_questions
from check import digest, require
from cqa_trial import FILES, PLAN, ROOT, WORK, read, tasks
from disconnected_trial import network
from paired_decisions import RESULTS, audit

from model_pool_mcp.qualification import seal


def load():
    network()
    report = read(RESULTS / "cqa.json")
    stamp = read(WORK / "seal")
    pin = read(PLAN)
    require(
        report["plan"] == stamp["plan"] == digest(PLAN)
        and report["receipts"]
        == digest(WORK / "seal")
        == (ROOT / "stamp").read_text().strip()
        and len(stamp["files"]) == pin["n"]
        and all(
            digest(WORK / f"{i:04}.json") == stamp["files"][f"{i:04}.json"]
            for i in range(pin["n"])
        ),
        "Sealed packets",
    )
    items, documents = tasks()
    require(seal(items) == pin["partition"], "Inventory")
    rows, reasons, costs, longest = cqa_score.audit(items, stamp, pin)
    require(
        reasons == report["decisions"]
        and costs == report["costs"]
        and longest == report["case_max"],
        "Measurements",
    )
    key = "qrels/english/test.tsv"
    require(digest(ROOT / key) == FILES[key], "Reference")
    labels = cqa_score.judgments(ROOT / key, {item[0] for item in items}, documents)
    metrics = cqa_savings.measure(rows, labels)
    require(all(report[k] == v for k, v in metrics.items()), "Reconciliation")
    observations = []
    for q, ids, guesses, _ in rows:
        outcomes = {
            name: "withheld"
            if index is None
            else "correct"
            if ids[index] in labels[q]
            else "wrong"
            for name, index in guesses.items()
        }
        observations.append((seal(q), outcomes))
    result = audit(list(duplicate_questions()), observations, ROOT / "transitions")
    return {**result, "source_adapter": digest(Path(__file__))}


if __name__ == "__main__":
    print(json.dumps(load(), sort_keys=True, indent=2, allow_nan=False))
