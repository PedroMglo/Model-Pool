"""Audit all like-for-like alternatives without changing the model catalog."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import ledger
from check import HERE, LOCK, digest, require
from paired import interval

from model_pool_mcp.qualification import review, seal

INDEX = HERE / "results/promotion-review.json"
FORECAST_FREQUENCY = {
    "daily_mae": "diária",
    "monthly_mae": "mensal",
    "quarterly_mae": "trimestral",
    "monthly_smape": "mensal",
    "quarterly_smape": "trimestral",
}


def match_key(row):
    return (
        row.scope,
        row.cases,
        row.metric,
        row.direction,
        row.engine,
        row.evaluator,
        row.preregistration,
    )


def candidate_key(candidate):
    scope = candidate.scope.model_dump(mode="json")
    # Keep every context variable except those specific to each population.
    for field in ("origin", "partition", "dataset", "universe", "eligible"):
        del scope[field]
    return seal(
        [
            scope,
            candidate.engine,
            candidate.metric,
            candidate.direction,
            candidate.configuration_sha256,
        ]
    )


def describe(pairs, outcome):
    """Keep native units and give each independent origin one vote."""
    first, target = pairs[0]
    data = {
        "capability": target.scope.capability,
        "language": target.scope.language,
        "domain": target.scope.domain,
        "metric": target.metric,
        "control": first.configuration,
        "candidate": target.configuration,
    }
    origins = [candidate.scope.origin for _, candidate in pairs]
    gains = outcome.get("gains")
    if not gains or any(value is None for value in gains):
        return {**data, "mean_gain": None, "gain_interval": None}
    return {
        **data,
        "mean_gain": math.fsum(gains) / len(gains),
        "gain_interval": interval(
            [(origin, gain, 1) for origin, gain in zip(origins, gains, strict=True)]
        ),
    }


def linked_diagnostics(rows, ready):
    """Show perturbations of a reviewed population without adding replications."""

    def identity(row):
        return (
            seal(
                row.scope.model_dump(
                    mode="json", exclude={"partition", "split", "eligible"}
                )
            ),
            row.engine,
            row.evaluator,
            row.preregistration,
            row.metric,
            row.direction,
            row.configuration_sha256,
            row.configuration,
        )

    if not ready:
        return []
    by_source = defaultdict(list)
    for row in rows:
        if row.scope.split == "diagnostic" and row.preregistration:
            by_source[identity(row)].append(row)
    found = []
    for row in sorted(rows, key=lambda r: r.key):
        if row.scope.split != "evaluation" or candidate_key(row) not in ready:
            continue
        for other in sorted(by_source[identity(row)], key=lambda r: r.key):
            observed = other.decisions
            found.append(
                {
                    "candidate": row.configuration,
                    "origin": row.scope.origin,
                    "evaluation": row.key,
                    "diagnostic": other.key,
                    "evaluation_eligible": row.scope.eligible,
                    "diagnostic_eligible": other.scope.eligible,
                    "accepted": observed.accepted if observed else None,
                    "failures": observed.failures if observed else None,
                    "evaluation_precision": row.decisions.precision
                    if row.decisions
                    else None,
                    "precision": observed.precision if observed else None,
                    "coverage": observed.accepted / other.scope.eligible
                    if observed
                    else None,
                    "warnings": [
                        b for b in other.blockers() if b != "no_independent_evaluation"
                    ],
                }
            )
    return found


def reference_audit(rows, candidates):
    """Keep evaluator baselines visible without treating them as MCP runs."""

    def key(row):
        return (
            seal(row.scope.model_dump(mode="json", exclude={"channel"})),
            row.cases,
            row.metric,
            row.direction,
            row.evaluator,
            row.preregistration,
        )

    controls = defaultdict(list)
    for row in rows:
        if row.scope.channel == "reference" and row.preregistration:
            controls[key(row)].append(row)
    results = []
    for candidate in sorted(candidates, key=lambda r: r.key):
        comparisons = []
        for control in sorted(controls[key(candidate)], key=lambda r: r.key):
            gain = None
            if control.score is not None and candidate.score is not None:
                gain = (candidate.score - control.score) * (
                    1 if candidate.direction == "max" else -1
                )
            comparisons.append(
                {
                    "reference": control.key,
                    "configuration": control.configuration,
                    "gain": gain,
                }
            )
        if any(c["gain"] is not None and c["gain"] <= 0 for c in comparisons):
            status = "not_beaten"
        elif not comparisons or any(c["gain"] is None for c in comparisons):
            status = "unknown"
        else:
            status = "better"
        results.append(
            {
                "measurement": candidate.key,
                "capability": candidate.scope.capability,
                "candidate": candidate.configuration,
                "origin": candidate.scope.origin,
                "metric": candidate.metric,
                "status": status,
                "comparisons": comparisons,
            }
        )
    return results


def transfer_review(rows, ready, references, diagnostics):
    """Keep the original comparison separate from evidence for a wider scope."""
    audit = {r["measurement"]: r for r in references}
    by_evaluation = defaultdict(list)
    for diagnostic in diagnostics:
        by_evaluation[diagnostic["evaluation"]].append(diagnostic)
    cohorts = defaultdict(list)
    for row in rows:
        key = candidate_key(row)
        if key in ready:
            cohorts[key].append(row)
    require(set(cohorts) == set(ready), "Missing review measurements")
    result = []
    for key in sorted(ready):
        members = sorted(cohorts[key], key=lambda r: r.key)
        checks = []
        for r in members:
            require(not r.blockers() and r.key in audit, "Unaudited candidate")
            ref = audit[r.key]["status"]
            warnings = set()
            if ref != "better":
                warnings.add("reference_" + ref)
            stress = by_evaluation[r.key]
            if not stress:
                warnings.add("no_linked_stress")
            for other in stress:
                if other["failures"] and "execution_failure" not in other["warnings"]:
                    warnings.add("stress_failure")
                if other["accepted"] == 0:
                    # The diagnostic can have no valid targets at all.
                    # No decisions do not demonstrate precision or an error.
                    warnings.add("stress_no_decisions")
                for issue in other["warnings"]:
                    if issue == "precision" and other["accepted"] == 0:
                        continue
                    warnings.add("stress_" + issue)
            checks.append(
                {
                    "measurement": r.key,
                    "origin": r.scope.origin,
                    "reference": ref,
                    "diagnostics": sorted(item["diagnostic"] for item in stress),
                    "limits": sorted(warnings),
                }
            )
        result.append(
            {
                "cohort": key,
                "configuration": members[0].configuration,
                "origins": checks,
                "supported_on_measured_variants": all(
                    not item["limits"] for item in checks
                ),
            }
        )
    return result


def resource_frontier(group, *, continuous=False):
    """Compare measured tradeoffs only within one direct evaluation."""
    rows = sorted(group, key=lambda x: x.key)
    if (
        not rows
        or rows[0].scope.channel not in ("ask", "analyze")
        or rows[0].scope.split != "evaluation"
    ):
        return None
    require(len({match_key(r) for r in rows}) == 1, "Mixed populations")
    if len({r.configuration_sha256 for r in rows}) < 2:
        return None

    def reasons(row):
        issues = row.blockers()
        if continuous:
            require(
                row.scope.capability == "forecast"
                and row.metric in FORECAST_FREQUENCY
                and row.direction == "min",
                "Expected daily forecast error, monthly or quarterly forecast error",
            )
            if row.decisions and not row.decisions.accepted:
                issues = [k for k in issues if k != "precision"]
            else:
                issues.append("not_continuous")
        if (
            row.decisions
            and row.decisions.failures
            and "execution_failure" not in issues
        ):
            issues.append("execution_failure")
        return issues

    candidates = [r for r in rows if not reasons(r)]
    outcome = {
        "capability": rows[0].scope.capability,
        "language": rows[0].scope.language,
        "origin": rows[0].scope.origin,
        "metric": rows[0].metric,
        "excluded": {r.key: reasons(r) for r in rows if r not in candidates},
        "eligible": [r.key for r in candidates],
        "dominated_by": {},
        "frontier": [],
    }
    if len(candidates) < 2:
        return {**outcome, "status": "insufficient_evidence"}
    if len({r.configuration_sha256 for r in candidates}) < len(candidates):
        return {**outcome, "status": "repeated_configuration"}
    if len({r.decisions.unambiguous for r in candidates}) != 1:
        return {**outcome, "status": "selection_population_mismatch"}

    def values(row):
        d, cost = row.decisions, row.resources
        return (
            row.score if row.direction == "max" else -row.score,
            *((d.precision, d.accepted) if not continuous else ()),
            d.selected_correctly,
            -cost.total_ms,
            -cost.p95_ms,
            -cost.max_rss_kib,
        )

    axes = {r.key: values(r) for r in candidates}
    for key, point in axes.items():
        better = [
            other
            for other, alternative in axes.items()
            if alternative != point
            and all(a >= b for a, b in zip(alternative, point, strict=True))
        ]
        if better:
            outcome["dominated_by"][key] = better
        else:
            outcome["frontier"].append(key)
    return {**outcome, "status": "measured"}


def alert_controls(rows):
    """Reconstruct counts only for a complete binary alert loss of FP + 5 FN."""
    audit = {}
    events = {}
    for row in sorted(rows, key=lambda x: x.key):
        if (
            row.scope.capability != "capacity_plan"
            or row.metric != "loss_per_horizon_miss_5"
            or row.scope.channel not in ("ask", "analyze")
            or row.scope.split != "evaluation"
        ):
            continue
        require(row.direction == "min", "Expected alert loss")
        n, d = row.cases, row.decisions
        result = {"measurement": row.key, "blockers": []}
        audit[row.key] = result
        if not d or d.failures or n != row.scope.eligible or row.score is None:
            result["blockers"].append("unknown_alert_cost")
            continue
        fp = d.accepted - d.correct
        loss = round(row.score * n)
        fn, remainder = divmod(loss - fp, 5)
        tn = n - d.accepted - fn
        require(
            min(fp, fn, tn) >= 0 and not remainder and loss / n == row.score,
            "Inconsistent alert counts or loss",
        )
        positive = d.correct + fn
        require(
            events.setdefault(match_key(row), positive) == positive,
            "Different alert labels in the same population",
        )
        always, never = n - positive, 5 * positive
        result.update(
            events=positive,
            fp=fp,
            fn=fn,
            loss=loss,
            always=always,
            never=never,
            sensitivity=d.correct / positive if positive else None,
            specificity=tn / always if always else None,
        )
        if not always or not never:
            result["blockers"].append("single_alert_class")
        if loss >= min(always, never):
            result["blockers"].append("constant_not_beaten")
    return audit


def summarize(rows):
    by_scope = defaultdict(list)
    cohorts = defaultdict(set)
    require(len({r.key for r in rows}) == len(rows), "Repeated measurement")
    for row in rows:
        by_scope[match_key(row)].append(row)
        cohorts[candidate_key(row)].add(row.key)

    eligible = []
    candidates = set()
    for row in rows:
        if not row.blockers():
            candidates.add(candidate_key(row))
            eligible.append(row)
    paired = defaultdict(list)
    missing = []
    for group in by_scope.values():
        for candidate in group:
            cohort = candidate_key(candidate)
            if cohort not in candidates:
                continue
            # Include unsuccessful replications even if they failed individual gates.
            controls = [
                r
                for r in group
                if r.configuration_sha256 != candidate.configuration_sha256
            ]
            if not controls and not candidate.blockers():
                missing.append(candidate.key)
            for control in controls:
                paired[cohort, control.configuration_sha256].append(
                    (control, candidate)
                )

    alerts = alert_controls(rows)
    decisions = []
    for (cohort, baseline), pairs in sorted(paired.items()):
        ordered = sorted(pairs, key=lambda p: (p[1].key, p[0].key))
        try:
            outcome = review(ordered)
        except ValueError as exc:
            if str(exc) != "Duplicate evidence origin":
                raise
            outcome = {
                "ready_for_review": False,
                "blockers": ["duplicate_origin_or_evidence"],
            }
        # A failed run can have no matching control at all, for example when
        # an interrupted candidate processed fewer cases. Keep that evidence.
        unpaired = cohorts[cohort] - {b.key for _, b in ordered}
        if unpaired:
            outcome["blockers"] = sorted([*outcome["blockers"], "unpaired_candidate"])
            outcome["ready_for_review"] = False
        decisions.append(
            {
                "target": seal([cohort, baseline]),
                "cohort": cohort,
                "pairs": [[a.key, b.key] for a, b in ordered],
                "unpaired": sorted(unpaired),
                **describe(ordered, outcome),
                **outcome,
            }
        )
    # Keep pair-level outcomes for diagnosis, but never recommend a candidate
    # on the strength of the easiest available comparison alone.
    for item in decisions:
        item["passed_pair"] = item["ready_for_review"]
        warnings = {
            blocker
            for _, key in item["pairs"]
            if key in alerts
            for blocker in alerts[key]["blockers"]
        }
        if warnings:
            item["ready_for_review"] = False
            item["blockers"].extend(sorted(warnings))
    failed = {d["cohort"] for d in decisions if not d["ready_for_review"]}
    ready = set()
    for item in decisions:
        if item["ready_for_review"] and item["cohort"] in failed:
            item["ready_for_review"] = False
            item["blockers"].append("other_control_not_beaten")
        if item["ready_for_review"]:
            ready.add(item["cohort"])
    stats = Counter(k for item in decisions for k in item["blockers"])
    if missing:
        stats["no_paired_alternative"] = len(missing)
    # Changes in population size are meaningful stress tests. Only exact
    # populations above may contribute a paired gain or a replication.
    diagnostics = linked_diagnostics(
        rows,
        {
            candidate_key(r)
            for r in rows
            if r.scope.channel in ("ask", "analyze")
            and r.scope.split == "evaluation"
            and r.preregistration
        },
    )
    reviewed = {r.key for r in rows if candidate_key(r) in ready}
    references = reference_audit(rows, eligible)
    return {
        "measurements": len(rows),
        "individual_passes": [
            r.summary() for r in sorted(eligible, key=lambda a: a.key)
        ],
        "without_alternative": sorted(missing),
        "comparisons": decisions,
        "blockers": dict(sorted(stats.items())),
        "review_cohorts": sorted(ready),
        "reference_audit": references,
        "transfer_review": transfer_review(rows, ready, references, diagnostics),
        "alert_controls": list(alerts.values()),
        "linked_diagnostics": [d for d in diagnostics if d["evaluation"] in reviewed],
        "stress_audit": diagnostics,
        "continuous_diagnostics": sorted(
            (
                front
                for group in by_scope.values()
                if group[0].scope.capability == "forecast"
                and group[0].metric in FORECAST_FREQUENCY
                and (front := resource_frontier(group, continuous=True))
            ),
            key=seal,
        ),
        "resource_frontiers": sorted(
            (
                front
                for group in by_scope.values()
                if (front := resource_frontier(group))
            ),
            key=seal,
        ),
        "ready_for_review": len(ready),
    }


def report():
    rows = ledger.build()
    require(ledger.index(rows) == ledger.read(ledger.INDEX), "Rebuild ledger first")
    return {
        "protocol": LOCK,
        "ledger": digest(ledger.INDEX),
        "adapter": digest(Path(__file__)),
        "paired": digest(HERE / "paired.py"),
        "uncertainty": "Descriptive 95% interval for mean gain in the original metric. Resample whole origins with equal weights, 2000 draws and seed 20261218. No interval for one origin, missing scores or duplicate evidence. Intervals do not affect review.",
        "criteria": digest(HERE.parent / "src/model_pool_mcp/qualification.py"),
        **summarize(rows),
        "scope": "Only candidate contexts with an individual pass enter review. Each observed alternative must be beaten on every replication in that context. Unpaired candidate evidence blocks review. Matching requires identical scope, population, engine, evaluator, registration, metric and direction. Count distinct candidates per context. Linked perturbations are warnings, never independent replications. The descriptive reference audit also compares individual passes to evaluator baselines across engines and channels, without adding MCP replications or certifying costs. For the binary FP + 5 FN cost, a post-hoc veto requires both classes and strict improvement over both constant policies in every origin. This veto cannot add candidates. Human review must still confirm scope, independence, robustness and control completeness. No profile changes.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
