"""Offline comparison of consumer proposals on the same open catalogue."""

from typing import Annotated

from pydantic import Field

from .open_set import open_set
from .qualification import Count, Positive, Record, read_record


class ReviewLimits(Record):
    error_cost: Count
    minimum_coverage: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
    max_p95_ms: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    max_peak_mib: Positive | None = None
    max_unsupported_percent: Annotated[int, Field(ge=0, le=100)] | None = None


def _stress(result, percent, limits):
    """Reweight the two populations without rounding projected counts."""
    known, outside = result["supported"], result["unsupported"]
    n, m = known["cases"], outside["cases"]
    weight = (100 - percent) * m
    correct = weight * known["correct"]
    wrong = weight * known["wrong"] + percent * n * outside["false"]
    proposed = correct + wrong
    coverage = proposed / (100 * n * m)
    # Beating blanket refusal means saving more omissions than errors cost.
    known_proposals = weight * (known["correct"] + known["wrong"])
    improves = known_proposals > limits.error_cost * wrong
    issues = []
    if not proposed or 100 * correct < 98 * proposed:
        issues.append("stress_precision")
    if coverage < limits.minimum_coverage:
        issues.append("stress_coverage_limit")
    if not improves:
        issues.append("stress_no_gain_over_withholding")
    return {
        "precision": correct / proposed if proposed else None,
        "coverage": coverage,
        "beats_withholding": improves,
        "issues": sorted(issues),
    }


def _issues(known, outside, result, limits):
    pooled = result["pooled"]
    issues = set()
    if not pooled["observed_precision_ge_98"]:
        issues.add("precision")
    if pooled["coverage"] < limits.minimum_coverage:
        issues.add("coverage_limit")
    if result["loss"]["total"] >= known.cases:
        issues.add("no_gain_over_withholding")
    for record in (known, outside):
        # Missing qualification evidence remains visible in the report. Never
        # excuse an observed violation or infer a resource cost from a ceiling.
        issues.update(
            set(record.blockers())
            - {
                "no_independent_evaluation",
                "not_mcp",
                "missing_audit",
                "missing_cost",
                "precision",
                "selection",
                "trace",
            }
        )
        d = record.decisions
        if d and d.traced is not None and d.traced != record.cases:
            issues.add("trace")
        if d and d.selection is not None and d.selection < 0.95:
            issues.add("selection")
        r = record.resources
        if limits.max_p95_ms and (not r or not 0 < r.p95_ms <= limits.max_p95_ms):
            issues.add("latency_limit")
        if limits.max_peak_mib and (
            not r or r.max_rss_kib > limits.max_peak_mib * 1024
        ):
            issues.add("memory_limit")
    return sorted(issues)


def review_options(pairs, limits: ReviewLimits):
    """Select a human review candidate only within one observed population."""
    options = {}
    costs = []
    context = None
    for known, outside in pairs:
        report = open_set(known, outside, limits.error_cost)
        scope = known.scope
        if scope.risk != "standard" or scope.channel not in ("joint", "reference"):
            raise ValueError("Expected standard-risk review evidence")
        identity = (
            scope.model_copy(update={"channel": "joint"}),
            outside.scope.partition,
            known.engine,
            known.evaluator,
            known.evidence,
            known.preregistration,
        )
        if context is not None and context != identity:
            raise ValueError("Incompatible review populations")
        context = identity
        name = known.configuration
        if name in options:
            raise ValueError("Duplicate rule")
        issues = _issues(known, outside, report, limits)
        pooled = report["pooled"]
        loss = report["loss"]["total"]
        options[name] = {
            "records": report["records"],
            "pooled": pooled,
            "loss": loss,
            "issues": issues,
            "qualification_blockers": sorted(
                set(known.blockers()) | set(outside.blockers())
            ),
        }
        if limits.max_unsupported_percent is not None:
            # Each gate is linear in the mixture after cross multiplication.
            # Both endpoints suffice. Keep all observed-population gates too.
            stress = {
                str(p): _stress(report, p, limits)
                for p in sorted({0, limits.max_unsupported_percent})
            }
            options[name]["stress"] = stress
            issues = sorted(set(issues).union(*(r["issues"] for r in stress.values())))
            options[name]["issues"] = issues
        if not issues:
            costs.append((loss, pooled["wrong"], -pooled["correct"], name))
    if not options:
        raise ValueError("Missing review options")
    return {
        "mode": "offline_only",
        "promotion": False,
        "limits": limits.model_dump(exclude={"max_unsupported_percent"})
        if limits.max_unsupported_percent is None
        else limits.model_dump(),
        "withhold_loss": context[0].eligible,
        "options": dict(sorted(options.items())),
        "choice": min(costs)[-1] if costs else None,
        "reason": None if costs else "no_eligible_rule",
    }


def review_report(paths, limits):
    if not paths or len(paths) % 2:
        raise ValueError("Expected supported and unsupported pairs")
    constraints = ReviewLimits.model_validate(limits)
    records = iter(map(read_record, paths))
    return review_options(zip(records, records, strict=True), constraints)
