"""Audit origin stability against historical choices and an independent cost ranking."""

import json
import math
import os
import subprocess
import sys
from collections import Counter

import fitcost
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.qualification import read_record, seal

PLAN = HERE / "transfer-gate-plan.json"
RESULT = HERE / "results/transfer-gate.json"
WHEEL = (
    HERE.parent
    / "artifacts/benchmarks/v1/rebuilt-transfergate/model_pool_mcp-0.5.1-py3-none-any.whl"
)
HISTORY = HERE / "results/stress-choice.json"
STUDIES = (
    "assignment",
    "link-cost",
    "adaptive",
    "distractors",
    "overlap-restart",
    "certainty",
    "choice-transfer",
    "audited-pairs",
    "priced-validation",
    "center-transfer",
)


def records():
    plans = {digest(HERE / f"{k}-plan.json"): k for k in STUDIES}
    subset = {k: [] for k in STUDIES}
    for key in read(HERE / "results/ledger.json")["records"]:
        row = read_record(fitcost.BASE / f"{key}.json")
        if (
            row.preregistration in plans
            and row.scope.channel in ("analyze", "ask")
            and row.scope.split in ("evaluation", "diagnostic")
        ):
            require(
                row.scope.capability == "align"
                and row.scope.protocol == LOCK
                and row.resources
                and row.decisions,
                "Incomplete measurement",
            )
            subset[plans[row.preregistration]].append(row)
    require(sum(map(len, subset.values())) == 501, "Record population")
    special = read(HERE / "choice-transfer-plan.json")
    rows = subset.pop("choice-transfer")
    for view in ("missing", "partial"):
        subset["choice-transfer-" + view] = [
            r
            for r in rows
            if r.scope.split == "evaluation"
            or r.scope.partition
            == seal(
                [
                    special["sources"][r.scope.origin]["partition"],
                    special["partition"],
                    view,
                ]
            )
        ]
    for group in subset.values():
        require(
            len({r.scope.origin for r in group}) == 3
            and len(group) == 6 * len({r.configuration for r in group}),
            "Panel",
        )
    return subset


def plan(panels):
    verify()
    wheel = read(HERE / "results/offline-transfergate.json")["installation"][
        "candidate"
    ]["wheel"]
    return {
        "protocol": LOCK,
        "wheel": wheel,
        "installed": check_install(WHEEL, wheel),
        "network": network(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "transfer_gate.py",
                "check.py",
                "fitcost.py",
                "context_migration.py",
                "disconnected_trial.py",
                "squad_context.py",
                "qualification_probe.py",
                "horizon_trial.py",
                "results/stress-choice.json",
            )
        },
        "panels": {
            k: {
                "registration": rows[0].preregistration,
                "count": len(rows),
                "records": seal(sorted(r.key for r in rows)),
                "channel": rows[0].scope.channel,
            }
            for k, rows in panels.items()
        },
        "profiles": fitcost.PROFILES,
        "scores": fitcost.SCORES,
        "design": "Historical replay of ten bilingual alignment studies on thirty applications. Separate the two linked diagnostics of choice-transfer. All 11 panels use all four original budgets. No new inferences or independent origins. Exclude one application with its diagnostic. Check the installed CLI choices against direct ranking of the two remaining applications, then score the excluded one. Cross-check all 72 overlapping folds against the previous study.",
        "criterion": "Retain a full stress choice only if all three peer choices match it and satisfy all gates on the withheld origin. Report refusals, changes of method, failures and excess evaluation time. Diagnostics never contribute to the cost ranking. No promotion.",
    }


def reference(rows, limits):
    issues = {}
    costs = {}
    for r in rows:
        key = r.scope.origin, r.configuration
        current = issues.setdefault(key, [])
        checks = fitcost.failures(r, limits)
        if r.scope.split == "evaluation":
            current[:0] = checks
            costs[key] = r.resources.total_ms
        else:
            current.extend(
                "stress." + v for v in checks if v != "no_independent_evaluation"
            )
    origins = sorted({k[0] for k in costs})
    names = sorted({k[1] for k in costs})

    def choose(group):
        return min(
            (
                (math.fsum(costs[o, m] for o in group), m)
                for m in names
                if all(not issues[o, m] for o in group)
            ),
            default=(None, None),
        )

    _, candidate = choose(origins)
    folds = {}
    for held in origins:
        _, name = choose([o for o in origins if o != held])
        best_ms, best = choose([held])
        problems = issues[held, name] if name else []
        if name:
            outcome = "fail" if problems else "pass"
        else:
            outcome = "missed" if best else "defer"
        folds[held] = {
            "choice": name,
            "issues": problems,
            "outcome": outcome,
            "held_ms": costs.get((held, name)),
            "fastest_eligible": best,
            "fastest_ms": best_ms,
            "excess_ms": costs[held, name] - best_ms if outcome == "pass" else None,
        }
    choice = (
        candidate
        if all(
            f["choice"] == candidate and f["outcome"] == "pass" for f in folds.values()
        )
        else None
    )
    return candidate, folds, choice


def run(panels):
    prior = read(HISTORY)["cases"]
    output = {}
    require(read(PLAN) == plan(panels), "Plan")
    verified = 0
    for profile, settings in fitcost.PROFILES.items():
        cohort = {}
        outcomes = Counter()
        reasons = Counter()
        for study, rows in panels.items():
            limits = {**settings, "score_limit": fitcost.SCORES[rows[0].metric]}
            candidate, folds, choice = reference(rows, limits)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "model_pool_mcp.cli",
                    "qualification",
                    "--transfer",
                    json.dumps(limits),
                    *(fitcost.BASE / f"{r.key}.json" for r in rows),
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
            require(
                not proc.stderr and os.fsencode(HERE.parent) not in proc.stdout,
                "Private paths or errors",
            )
            data = json.loads(proc.stdout)
            answer = data["selection"]
            require(
                data["experiments"] == [r.summary() for r in rows]
                and answer["mode"] == "offline_only"
                and answer["promotion"] is False
                and answer["stress_choice"] == candidate
                and answer["choice"] == choice
                and set(folds) == set(answer["transfer"]),
                "Selection",
            )
            for held, expected in folds.items():
                actual = answer["transfer"][held]
                require(all(actual[k] == v for k, v in expected.items()), "Fold audit")
                outcomes[actual["outcome"]] += 1
                for item in prior[profile]:
                    if (
                        item["study"] == study.removesuffix("-restart")
                        and item["origin"] == held
                    ):
                        require(
                            item["stress"] == actual["choice"]
                            and (
                                not actual["choice"]
                                or item["issues"][actual["choice"]] == actual["issues"]
                            ),
                            "Historical choice",
                        )
                        verified += 1
            reasons[answer["reason"] or "retained"] += 1
            cohort[study] = {
                "stress": candidate,
                "choice": choice,
                "reason": answer["reason"],
                "folds": answer["transfer"],
                "response": seal(data),
            }
        output[profile] = {
            "outcomes": dict(outcomes),
            "reasons": dict(reasons),
            "panels": cohort,
        }
    require(
        verified == 72 and plan(panels) == read(PLAN), "Historical coverage or drift"
    )
    return {
        "plan": digest(PLAN),
        "verified": verified,
        "profiles": output,
        "promotion": False,
    }


if __name__ == "__main__":
    panels = records()
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan(panels))
    elif sys.argv[1:] == ["run"]:
        save(RESULT, run(panels))
    elif sys.argv[1:] == ["check"]:
        require(run(panels) == read(RESULT), "Receipt")
    else:
        raise SystemExit("Expected pin, run or check")
