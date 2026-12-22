"""Descriptive leave-one-origin-out replay. Never infer or promote a model."""

import json
from pathlib import Path

import audited_selection as selection
import stress_choice
from check import HERE, digest, require
from squad_context import read

from model_pool_mcp.qualification import SelectionLimits, select_with_stress

COST = "paraphrase-minilm-centered"
TEAM = "assignment"


def replay(rows, held):
    training = [r for r in rows if r.scope.origin != held]
    require(
        len(training) == 36 and {r.scope.origin for r in training}.isdisjoint({held}),
        "Split",
    )
    limits = SelectionLimits(**selection.LIMITS)
    result = stress_choice.invoke(
        "--stress", [r.key for r in training], selection.LIMITS
    )
    require(result == select_with_stress(training, limits), "CLI disagreement")
    ranking = {}
    for name, option in result["options"].items():
        if option["rejected"]:
            continue
        subset = [
            r
            for r in training
            if r.configuration == name and r.scope.split == "evaluation"
        ]
        require(
            len(subset) == 2 and len({s.cases for s in subset}) == 1, "Training size"
        )
        ranking[name] = (
            sum(r.score * r.cases for r in subset),
            option["total_ms"],
            name,
        )
    require(ranking and result["choice"] in ranking, "Empty comparison")
    methods = {"speed": result["choice"], "loss": min(ranking.values())[-1]}
    test = {}
    for strategy, name in methods.items():
        subset = [r for r in rows if r.scope.origin == held and r.configuration == name]
        require(len(subset) == 2, "Test size")
        test[strategy] = {"name": name, "eligibility": {}}
        for r in subset:
            reasons = [x for x in r.blockers() if x != "no_independent_evaluation"]
            if r.decisions.accepted < limits.minimum_coverage * r.cases:
                reasons.append("coverage_limit")
            if r.score > limits.score_limit:
                reasons.append("score_limit")
            test[strategy]["eligibility"][r.scope.split] = reasons
    return {
        "training": sorted(result["origins"]),
        "eligible": sorted(ranking),
        "test": test,
    }


def comparison(view):
    control, candidate = (view["methods"][k] for k in (COST, TEAM))
    avoided = control["wrong"] - candidate["wrong"]
    recovered = control["skipped"] - candidate["skipped"]
    delta = control["loss"] - candidate["loss"]
    require(delta == avoided * 10 + recovered, "Cost accounting")
    extra = view["efficiency"][TEAM]["total_ms"] - view["efficiency"][COST]["total_ms"]
    return {
        "fewer_errors": avoided,
        "fewer_omissions": recovered,
        "loss_saved": delta,
        "extra_ms": extra,
        "extra_ms_per_saved_loss": extra / delta if delta > 0 else None,
    }


def report():
    rows, _ = selection.inputs()
    accepted = {
        k
        for k, v in read(selection.OUTPUT)["stress"]["options"].items()
        if not v["rejected"]
    }
    require(accepted == {COST, TEAM}, "Changed comparison")
    paths = [
        HERE / "results" / f"{k}.json" for k in ("choice-transfer", "audited-pairs")
    ]
    contrasts = {}
    for path in paths:
        data = read(path)
        contrasts[path.stem] = {
            app: {v: comparison(group[v]) for v in ("complete", "partial")}
            for app, group in data["results"].items()
        }
    return {
        "adapter": digest(Path(__file__)),
        "studies": {p.name: digest(p) for p in paths},
        "selection": digest(selection.OUTPUT),
        "control": COST,
        "team": TEAM,
        "replay": {k: replay(rows, k) for k in sorted({r.scope.origin for r in rows})},
        "contrasts": contrasts,
        "promotion": False,
        "scope": "Post hoc. Reuse known measurements. Choose the fastest eligible method or the least primary loss among eligible methods with time as tiebreaker. Both must pass the paired stress gates on two other origins. The separate cost comparison uses two options chosen after observing all three audited applications. Historical measurements have incomplete audits. No independent replication inferred.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
