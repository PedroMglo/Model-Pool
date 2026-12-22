"""Supplementary policy frozen during inference, before reading any passage outcomes."""

import json
import sys

import passage_score as scorer
import passage_trial as trial
from check import HERE, digest, require
from horizon_trial import save

from examples.passage_review import shortlist

PLAN = HERE / "passage-review-plan.json"


def plan():
    return {
        "parent": digest(trial.PLAN),
        "files": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/passage_review.py",
                "examples/passage_review.py",
                "benchmarks/passage_score.py",
                "benchmarks/paired.py",
            )
        },
        "rules": ["unique", "supported", "unanimous"],
        "false_costs": [1, 10, 50],
        "primary": "Per language compare requiring two actual unique first-place votes vs any unique final leader. Wrong suggestions cost ten, withholding costs one, correct costs zero. Unanimity and costs one and fifty secondary.",
        "scope": "Consumer simulation on actual adaptive votes. Supplement fixed during collection, prior to examining predictions. No claim verification, deployment or promotion.",
    }


def compare(samples, pin):
    results = {}
    for rule in pin["rules"]:
        good = bad = 0
        for gold, output in samples:
            suggestion = shortlist(output["top"], output["votes"], rule=rule)
            if suggestion is not None:
                good += suggestion == gold
                bad += suggestion != gold
        n = len(samples)
        accepted = good + bad
        results[rule] = {
            "correct": good,
            "wrong": bad,
            "withheld": n - accepted,
            "precision": good / accepted if accepted else None,
            "coverage": accepted / n,
            "cost": {str(w): n - accepted + bad * w for w in pin["false_costs"]},
        }
    return results


def score():
    pin = plan()
    parent = HERE / "results/passage.json"
    original = json.loads(parent.read_text())
    require(
        pin == json.loads(PLAN.read_text()) and original == scorer.score(),
        "Input drift",
    )
    results = {}
    for lang in trial.LANG:
        samples = []
        for i, (_, _, gold) in enumerate(trial.cases(lang)):
            path = trial.WORK / f"{lang}-{i:02}.json"
            samples.append((gold, json.loads(path.read_text())["replies"]["adaptive"]))
        results[lang] = compare(samples, pin)
        baseline = original["results"][lang]["methods"]["adaptive"]
        row = results[lang]["unique"]
        require(
            row["correct"] == baseline["hits"]
            and row["withheld"] == len(samples) - baseline["unique"],
            "Reference",
        )
    return {
        "plan": digest(PLAN),
        "source": digest(parent),
        "results": results,
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        require(not (trial.WORK / "seal").exists(), "Inference complete")
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["score"], "pin | score")
        print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
