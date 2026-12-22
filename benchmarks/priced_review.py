"""Report held-out net benefits separately from descriptive best-in-test results."""

import json
from pathlib import Path
from zipfile import ZipFile

import audited_records
import priced_records
from additional_records import read
from check import HERE, digest, require

from model_pool_mcp.tradeoff import TradeoffLimits, tradeoff

OUTPUT = HERE / "results/priced-review.json"
BASELINE = "paraphrase-minilm-centered"
TEAM = "assignment"


def deltas(group, price):
    methods = group["methods"]
    elapsed = group["efficiency"]
    base, team = (methods[k] for k in (BASELINE, TEAM))
    avoided = base["wrong"] - team["wrong"]
    recovered = base["skipped"] - team["skipped"]
    saved = 10 * avoided + recovered
    require(saved == base["loss"] - team["loss"], "Inconsistent losses")
    extra = elapsed[TEAM]["total_ms"] - elapsed[BASELINE]["total_ms"]
    value = saved * price - extra
    return {
        "fewer_errors": avoided,
        "fewer_omissions": recovered,
        "saved": saved,
        "extra_ms": extra,
        "net_ms": value,
        "acceptable": saved >= 0 and value >= 0,
        "break_even_ms": extra / saved if saved > 0 and extra > 0 else None,
    }


def issues(record, limits):
    problems = set(record.blockers())
    if record.scope.split == "diagnostic":
        problems.discard("no_independent_evaluation")
    if record.score is None or record.score > limits.score_limit:
        problems.add("score_limit")
    if (
        not record.decisions
        or record.decisions.accepted < limits.minimum_coverage * record.scope.eligible
    ):
        problems.add("coverage_limit")
    if not record.resources or record.resources.p95_ms > limits.max_p95_ms:
        problems.add("latency_limit")
    return sorted(problems)


def evaluate(profile, results, targets):
    limits = TradeoffLimits(**profile["limits"])
    choice = profile["choice"]
    require(
        choice in (BASELINE, TEAM)
        and profile["fastest_choice"] == BASELINE
        and not profile["promotion"],
        "Training selection",
    )
    outcomes = {}
    for app in priced_records.APPS:
        views = {}
        for view, split in (("complete", "evaluation"), ("partial", "diagnostic")):
            group = results[app][view]
            rows = {
                r.configuration: r
                for r in targets
                if r.scope.origin == app and r.scope.split == split
            }
            require(
                len(rows) == 9 and set(rows) == set(profile["options"]),
                "Missing held-out method",
            )
            rejected = {k: f for k, row in rows.items() if (f := issues(row, limits))}
            views[view] = {
                "rejected": rejected,
                "choice_valid": choice not in rejected,
                "team_vs_single": deltas(group, limits.ms_per_loss_unit),
                "loss_controls_not_beaten": sorted(
                    k
                    for k, m in group["methods"].items()
                    if k != choice and m["loss"] <= group["methods"][choice]["loss"]
                ),
            }
        outcomes[app] = {
            "views": views,
            "passed": all(g["choice_valid"] for g in views.values()),
            "pair_supported": all(
                not ({TEAM, BASELINE} & g["rejected"].keys())
                and g["team_vs_single"]["acceptable"]
                for g in views.values()
            ),
        }
    complete = deltas(results["pooled"]["complete"], limits.ms_per_loss_unit)
    return {
        "choice": choice,
        "limits": profile["limits"],
        "by_origin": outcomes,
        "passed": sum(o["passed"] for o in outcomes.values()),
        "primary_net_ms": complete["net_ms"],
        "team_supported": all(o["pair_supported"] for o in outcomes.values())
        and complete["net_ms"] > 0,
        "diagnostic_net_ms": deltas(
            results["pooled"]["partial"], limits.ms_per_loss_unit
        )["net_ms"],
    }


def training_rows():
    return [r for r in audited_records.records() if r.scope.channel == "ask"]


def report():
    pin = read(priced_records.PLAN)
    raw = read(priced_records.OUTPUT)
    old = read(audited_records.PLAN)
    training = training_rows()
    targets = [r for r in priced_records.records() if r.scope.channel == "ask"]
    require(
        len(training) == len(targets) == 54
        and not {r.scope.origin for r in training} & {r.scope.origin for r in targets}
        and not {r.scope.dataset for r in training} & {r.scope.dataset for r in targets}
        and old["hardware"] == pin["hardware"]
        and old["models"] == pin["models"]
        and old["requests"] == pin["requests"]
        and old["policy"] == pin["policy"]
        and old["engine"] != pin["engine"],
        "Study separation",
    )
    comparisons = {}
    for name, p in pin["profiles"].items():
        require(
            p == tradeoff(training, TradeoffLimits(**p["limits"])), "Choice changed"
        )
        comparisons[name] = evaluate(p, raw["results"], targets)
    return {
        "adapter": digest(Path(__file__)),
        "records": digest(HERE / "priced_records.py"),
        "plan": digest(priced_records.PLAN),
        "predictions": digest(priced_records.OUTPUT),
        "primary": "15s-5000ms",
        "profiles": comparisons,
        "promotion": False,
        "scope": "Training origins disjoint from test. Choices from training only. Net benefit is a time equivalent under each assumed price. Only complete lists count toward primary value. Paired diagnostics may veto. Both alternatives must pass the limits for a supported pair. Passing a price comparison cannot establish dominance over all fixed controls.",
    }


def compare_packages(old, new):
    require(
        digest(old) == read(audited_records.PLAN)["wheel"]
        and digest(new) == read(priced_records.PLAN)["wheel"],
        "Wheel drift",
    )
    with ZipFile(old) as a, ZipFile(new) as b:
        files = sorted(
            k
            for k in set(a.namelist()) | set(b.namelist())
            if k.startswith("model_pool_mcp/")
        )
        changed = [
            k
            for k in files
            if k not in a.namelist() or k not in b.namelist() or a.read(k) != b.read(k)
        ]
        require(
            changed == ["model_pool_mcp/cli.py", "model_pool_mcp/tradeoff.py"],
            "Inference changed",
        )
        return {
            "files": len(files),
            "changed": changed,
            "old": digest(old),
            "new": digest(new),
        }


if __name__ == "__main__":
    import sys

    import audited_score
    import priced_pairs
    import priced_validation

    if sys.argv[1:] == ["--score"]:
        with priced_validation.context():
            result = audited_score.report()
    elif not sys.argv[1:]:
        result = report() | {
            "packages": compare_packages(
                priced_pairs.trial.prior.WHEEL, priced_pairs.WHEEL
            )
        }
    else:
        raise SystemExit(2)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
