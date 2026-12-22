"""Replay a conservative top-one stopping rule before revealing MiniLM votes."""

import json
import math
import sys
from pathlib import Path

import passage_score as scorer
import passage_trial as trial
from check import HERE, digest, require
from horizon_trial import save

PLAN = HERE / "passage-bound-plan.json"


def stable_first(votes):
    """Return a sufficient certificate under one further complete ranking."""
    n = len(votes)
    if not 2 <= n <= 16:
        raise ValueError("Candidate count")
    scores = []
    for row in votes:
        if not {trial.A} <= row.keys() <= {trial.A, "bm25"} or not all(
            type(rank) in (float, int) and 1 <= rank <= n for rank in row.values()
        ):
            raise ValueError("Incomplete primary or unexpected votes")
        scores.append(math.fsum(1 / (60 + rank) for rank in row.values()))
    first, runner = sorted(range(n), key=lambda i: -scores[i])[:2]
    lower = scores[first] + 1 / (60 + n)
    upper = scores[runner] + 1 / 61
    # Wider than the engine's 1e-12 relative tie tolerance and summation error.
    return (
        first
        if lower > upper and not math.isclose(lower, upper, rel_tol=2e-12)
        else None
    )


def plan():
    return {
        "parent": digest(trial.PLAN),
        "scorer": digest(HERE / "passage_score.py"),
        "adapter": digest(Path(__file__)),
        "hypothesis": "One more complete equal-weight ballot cannot change a sole top if the primary winner at its worst rank beats the runner-up at its best. Only BM25 and E5 visible to the rule.",
        "metrics": "Verify zero top deviations from full fusion per language, count calls saved vs always using MiniLM and attribution vs actual consensus. Ties fail. No claim for lower ranks, correctness or model verification.",
        "scope": "Counterfactual only. Frozen during inference, prior to examining predictions. No promotion.",
    }


def score():
    parent = HERE / "results/passage.json"
    original = json.loads(parent.read_text())
    require(
        plan() == json.loads(PLAN.read_text()) and original == scorer.score(),
        "Input drift",
    )
    results = {}
    for lang in trial.LANG:
        cells = {}
        for i, (_, _, gold) in enumerate(trial.cases(lang)):
            path = trial.WORK / f"{lang}-{i:02}.json"
            arms = json.loads(path.read_text())["replies"]
            winner = stable_first(arms["primary"]["votes"])
            stopped, ranking = scorer.reconcile(arms)
            label = ("stable" if winner is not None else "uncertain") + (
                "_consensus" if stopped else "_escalated"
            )
            cell = cells.setdefault(
                label,
                {
                    "n": 0,
                    "changed": 0,
                    "adaptive_hits": 0,
                    "full_hits": 0,
                    "violations": 0,
                },
            )
            cell["n"] += 1
            cell["violations"] += winner is not None and [winner] != ranking["full"]
            cell["changed"] += ranking["adaptive"] != ranking["full"]
            cell["adaptive_hits"] += ranking["adaptive"] == [gold]
            cell["full_hits"] += ranking["full"] == [gold]
        results[lang] = cells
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
