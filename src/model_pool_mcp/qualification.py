"""Offline, aggregate-only qualification evidence. Never loaded as a routing policy."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import Capability

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")]
Count = Annotated[int, Field(ge=0)]
Duration = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Positive = Annotated[int, Field(gt=0)]


def seal(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Budget(Record):
    seconds: Positive
    mib: Positive
    threads: Positive
    steps: Positive
    case_seconds: Positive | None = None

    @model_validator(mode="after")
    def check_limits(self):
        if self.case_seconds is not None and self.case_seconds < self.seconds:
            raise ValueError("Total case budget below request limit")
        return self

    def within_limits(self):
        return (
            self.seconds <= 1200
            and self.mib <= 65536
            and self.threads <= 16
            and self.steps <= 64
        )


class Scope(Record):
    protocol: Digest
    dataset: Digest
    partition: Digest
    origin: Label
    split: Literal["dev", "evaluation", "replay", "diagnostic"]
    capability: Capability
    language: Label
    domain: Label
    difficulty: Label
    risk: Literal["standard", "critical"]
    hardware: Digest | None
    budget: Budget | None
    channel: Literal["component", "analyze", "ask", "cli", "reference", "joint"]
    universe: Positive
    eligible: Positive

    @model_validator(mode="after")
    def check_population(self):
        if self.eligible > self.universe:
            raise ValueError("Eligibility exceeds universe")
        return self


class Decisions(Record):
    accepted: Count
    correct: Count
    verified: Count | None = None
    unambiguous: Count | None = None
    selected_correctly: Count | None = None
    traced: Count | None = None
    failures: Count
    forbidden_operations: Count | None = None
    deterministic_model_calls: Count | None = None
    exact_generation: Count | None = None
    downloads: Count | None = None
    leaks: Count | None = None
    empty_successes: Count | None = None
    budget_violations: Count | None = None

    @property
    def precision(self):
        return self.correct / self.accepted if self.accepted else None

    @property
    def selection(self):
        if self.unambiguous and self.selected_correctly is not None:
            return self.selected_correctly / self.unambiguous
        return None


class Resources(Record):
    p50_ms: Duration
    p95_ms: Duration
    max_rss_kib: Positive
    total_ms: Duration | None = None

    @model_validator(mode="after")
    def check_quantiles(self):
        if self.p50_ms > self.p95_ms:
            raise ValueError("Unordered latency quantiles")
        if self.total_ms is not None and self.total_ms < self.p95_ms:
            raise ValueError("Total duration below latency quantile")
        return self


class Experiment(Record):
    schema_version: Literal[1] = 1
    scope: Scope
    engine: Digest
    evaluator: Digest
    evidence: Digest
    configuration: Label
    # Hash of the ordered participant identifiers, revisions and settings.
    configuration_sha256: Digest
    metric: Label
    direction: Literal["min", "max"]
    score: Annotated[float, Field(allow_inf_nan=False)] | None
    cases: Positive
    decisions: Decisions | None = None
    resources: Resources | None = None
    # Only a pre-registered, independent campaign may support a promotion.
    preregistration: Digest | None = None

    @model_validator(mode="after")
    def check_counts(self):
        d = self.decisions
        if self.cases > self.scope.eligible or (
            d
            and (
                max(d.correct, d.verified or 0) > d.accepted
                or d.accepted + d.failures > self.cases
                or (d.selected_correctly or 0) > (d.unambiguous or 0)
                or max(d.unambiguous or 0, d.traced or 0) > self.cases
            )
        ):
            raise ValueError("Inconsistent case counts")
        return self

    @property
    def key(self):
        return seal(self.model_dump(mode="json"))

    def blockers(self):
        s, d, r = self.scope, self.decisions, self.resources
        reasons = []
        if s.split != "evaluation" or not self.preregistration:
            reasons.append("no_independent_evaluation")
        if s.channel not in ("analyze", "ask"):
            reasons.append("not_mcp")
        if self.score is None or self.cases != s.eligible:
            reasons.append("incomplete")
        if not s.hardware or not s.budget or not s.budget.case_seconds:
            reasons.append("uncontrolled_environment")
        if s.budget and not s.budget.within_limits():
            reasons.append("budget_ceiling")
        if not r or not r.total_ms:
            reasons.append("missing_cost")
        elif s.budget and (
            r.max_rss_kib > s.budget.mib * 1024 or r.p95_ms > s.budget.seconds * 1000
        ):
            reasons.append("resource_limit")
        if not d:
            return reasons + ["missing_audit"]
        if d.failures:
            reasons.append("execution_failure")
        if d.selection is None or d.selection < 0.95:
            reasons.append("selection")
        if d.precision is None or d.precision < 0.98:
            reasons.append("precision")
        if d.traced != self.cases:
            reasons.append("trace")
        if s.risk == "critical" and d.verified != d.accepted:
            reasons.append("verification")
        for field in (
            "forbidden_operations",
            "deterministic_model_calls",
            "exact_generation",
            "downloads",
            "leaks",
            "empty_successes",
            "budget_violations",
        ):
            if getattr(d, field) is None:
                if "missing_audit" not in reasons:
                    reasons.append("missing_audit")
            elif getattr(d, field):
                reasons.append(field)
        return reasons

    def summary(self):
        d, r = self.decisions, self.resources
        return {
            "id": self.key,
            "configuration": self.configuration,
            "capability": self.scope.capability,
            "language": self.scope.language,
            "origin": self.scope.origin,
            "split": self.scope.split,
            "channel": self.scope.channel,
            "risk": self.scope.risk,
            "cases": self.cases,
            "universe": self.scope.universe,
            "eligible": self.scope.eligible,
            "accepted": d.accepted if d else None,
            "verified": d.verified if d else None,
            "traced": d.traced if d else None,
            "failures": d.failures if d else None,
            "metric": self.metric,
            "score": self.score,
            "eligibility": self.scope.eligible / self.scope.universe,
            "coverage": d.accepted / self.scope.eligible if d else None,
            "precision": d.precision if d else None,
            "selection": d.selection if d else None,
            "ms_per_correct": r.total_ms / d.correct
            if d and d.correct and r and r.total_ms is not None
            else None,
            "blockers": self.blockers(),
        }


def compare(control: Experiment, candidate: Experiment):
    """Positive gain is better. Unknown budgets only permit descriptive comparisons."""
    for field in (
        "scope",
        "cases",
        "metric",
        "direction",
        "engine",
        "evaluator",
        "preregistration",
    ):
        if getattr(control, field) != getattr(candidate, field):
            raise ValueError(f"Unpaired experiment field {field}")
    if control.configuration_sha256 == candidate.configuration_sha256:
        raise ValueError("Identical configurations")
    if control.score is None or candidate.score is None:
        return None
    return (candidate.score - control.score) * (1 if control.direction == "max" else -1)


def paired_cost(control, candidate):
    """Signed differences in native units. Unknown costs stay unknown."""
    old, new = control.resources, candidate.resources
    before = control.summary()["ms_per_correct"]
    after = candidate.summary()["ms_per_correct"]
    return {
        "origin": candidate.scope.origin,
        "total_ms_delta": (
            new.total_ms - old.total_ms
            if old and new and old.total_ms is not None and new.total_ms is not None
            else None
        ),
        "ms_per_correct_delta": (
            after - before if after is not None and before is not None else None
        ),
        "p95_ms_delta": new.p95_ms - old.p95_ms if old and new else None,
        "peak_kib_delta": new.max_rss_kib - old.max_rss_kib if old and new else None,
    }


def _target(row):
    s = row.scope
    return (
        s.protocol,
        s.capability,
        s.language,
        s.domain,
        s.difficulty,
        s.risk,
        s.hardware,
        s.budget,
        s.channel,
        row.engine,
        row.metric,
        row.direction,
    )


def review(pairs):
    """Return a review recommendation only, never modify installed profiles."""
    pairs = list(pairs)
    if not pairs:
        raise ValueError("No experiment pairs")
    origins, datasets, partitions, evidence = set(), set(), set(), set()
    evaluators = set()
    target = None
    gains = []
    costs = []
    blockers = set()
    for control, candidate in pairs:
        gain = compare(control, candidate)
        gains.append(gain)
        costs.append(paired_cost(control, candidate))
        s = candidate.scope
        identity = (
            _target(candidate),
            control.configuration_sha256,
            candidate.configuration_sha256,
        )
        if target is not None and target != identity:
            raise ValueError("Mixed qualification targets")
        target = identity
        evaluators.add(candidate.evaluator)
        if (
            s.origin in origins
            or s.dataset in datasets
            or s.partition in partitions
            or candidate.evidence in evidence
            or control.evidence in evidence
        ):
            raise ValueError("Duplicate evidence origin")
        origins.add(s.origin)
        datasets.add(s.dataset)
        partitions.add(s.partition)
        evidence.update((candidate.evidence, control.evidence))
        blockers.update(candidate.blockers())
        if gain is None or gain <= 0:
            blockers.add("no_gain")
        if (
            not control.decisions
            or not candidate.decisions
            or (candidate.decisions.accepted < control.decisions.accepted)
        ):
            blockers.add("coverage_unproven")
        if not control.resources or not control.resources.total_ms:
            blockers.add("missing_control_cost")
        # A weak baseline can be informative. A baseline with unsafe operations,
        # missing audit evidence or unequal selection denominators cannot qualify a gain.
        control_issues = set(control.blockers())
        if control_issues & {"resource_limit", "budget_ceiling"}:
            blockers.add("control_over_budget")
        for issue in control_issues - {
            "resource_limit",
            "budget_ceiling",
            "budget_violations",
            "missing_cost",
            "precision",
            "selection",
            "no_independent_evaluation",
            "not_mcp",
            "incomplete",
            "uncontrolled_environment",
        }:
            blockers.add(f"control_{issue}")
        if control.decisions and candidate.decisions:
            if control.decisions.unambiguous != candidate.decisions.unambiguous:
                blockers.add("selection_population_mismatch")
            if control.decisions.selection is None:
                blockers.add("control_selection_unproven")
        if not control.decisions or control.decisions.budget_violations is None:
            blockers.add("control_budget_unproven")
        if control.decisions and control.decisions.budget_violations:
            blockers.add("control_over_budget")
    if len(origins) < 2:
        blockers.add("no_replication")
    if len(evaluators) != 1:
        blockers.add("mixed_evaluators")
        # A common label is insufficient to average incompatible scores.
        gains = [None] * len(pairs)
    return {
        "gains": gains,
        "paired_costs": costs,
        "blockers": sorted(blockers),
        "ready_for_review": not blockers,
    }


def read_record(path):
    """Validate a local aggregate named by its digest. Never include raw data in errors."""
    try:
        with path.open("rb") as stream:
            data = stream.read(65537)
        if len(data) > 65536:
            raise ValueError
        row = Experiment.model_validate_json(data)
        if path.name != row.key + ".json":
            raise ValueError
        return row
    except (OSError, ValueError):
        raise ValueError("Invalid experiment record") from None


class SelectionLimits(Record):
    """Additional requirements on every origin, on top of the qualification gates."""

    score_limit: Annotated[float, Field(allow_inf_nan=False)]
    minimum_coverage: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
    max_p95_ms: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    max_peak_mib: Positive | None = None


def _selection_issues(row, limits):
    issues = row.blockers()
    d, r = row.decisions, row.resources
    if not d or d.accepted / row.scope.eligible < limits.minimum_coverage:
        issues.append("coverage_limit")
    if row.score is None or (
        row.score < limits.score_limit
        if row.direction == "max"
        else row.score > limits.score_limit
    ):
        issues.append("score_limit")
    if limits.max_p95_ms and (not r or not 0 < r.p95_ms <= limits.max_p95_ms):
        issues.append("latency_limit")
    if limits.max_peak_mib and (not r or r.max_rss_kib > limits.max_peak_mib * 1024):
        issues.append("memory_limit")
    return issues


def comparison_matrix(rows):
    """Validate a rectangular, paired set of alternatives across distinct origins."""
    ordered = sorted(rows, key=lambda x: (x.scope.origin, x.configuration))
    if not ordered:
        raise ValueError("Missing experiments")
    first = ordered[0]
    configs, origins, evidence = {}, {}, {}
    populations = {}
    matrix = {}
    for row in ordered:
        origin, name = row.scope.origin, row.configuration
        if _target(row) != _target(first) or row.evaluator != first.evaluator:
            raise ValueError("Mixed selection targets")
        if (
            configs.setdefault(name, row.configuration_sha256)
            != row.configuration_sha256
        ):
            raise ValueError("Changed configuration")
        if evidence.setdefault(row.evidence, origin) != origin:
            raise ValueError("Repeated evidence")
        group = matrix.setdefault(name, {})
        if origin in group:
            raise ValueError("Duplicate observation")
        group[origin] = row
        reference = origins.setdefault(origin, row)
        if row is not reference:
            compare(reference, row)
        # A missing audit in the first alternative must not conceal a
        # population mismatch between any of the remaining alternatives.
        if row.decisions:
            count = row.decisions.unambiguous
            if populations.setdefault(origin, count) != count:
                raise ValueError("Selection population mismatch")
    if len(configs) < 2 or len(set(configs.values())) != len(configs):
        raise ValueError("Need distinct alternatives")
    for field in ("dataset", "partition"):
        if len({getattr(r.scope, field) for r in origins.values()}) != len(origins):
            raise ValueError("Repeated population")
    if any(group.keys() != origins.keys() for group in matrix.values()):
        raise ValueError("Incomplete comparison")
    return first, origins, configs, matrix


def select(rows, limits: SelectionLimits):
    """Rank observed configurations only. Never change a profile or admit a request."""
    import math

    first, origins, configs, matrix = comparison_matrix(rows)
    options = {}
    costs = []
    for name in sorted(matrix):
        group = matrix[name]
        rejected = {
            origin: issues
            for origin, row in group.items()
            if (issues := _selection_issues(row, limits))
        }
        duration = None
        if all(r.resources and r.resources.total_ms for r in group.values()):
            try:
                duration = math.fsum(r.resources.total_ms for r in group.values())
            except OverflowError:
                raise ValueError("Invalid total cost") from None
        options[name] = {
            "configuration_sha256": configs[name],
            "total_ms": duration,
            "rejected": rejected,
            "records": {k: v.key for k, v in group.items()},
        }
        if not rejected and duration is not None:
            costs.append((duration, name))
    reason = None
    if len(origins) < 2:
        reason = "no_replication"
    elif not costs:
        reason = "no_eligible_configuration"
    return {
        "mode": "offline_only",
        "target": {
            "engine": first.engine,
            "evaluator": first.evaluator,
            **first.scope.model_dump(
                exclude={
                    "dataset",
                    "partition",
                    "origin",
                    "split",
                    "universe",
                    "eligible",
                }
            ),
        },
        "metric": first.metric,
        "direction": first.direction,
        "limits": limits.model_dump(),
        "origins": list(origins),
        "options": options,
        "choice": None if reason else min(costs)[1],
        "reason": reason,
    }


def select_with_stress(rows, limits: SelectionLimits):
    """Veto fragile options without treating a perturbation as another origin."""
    primary, stress = [], []
    for row in rows:
        if row.scope.split == "evaluation":
            primary.append(row)
        elif row.scope.split == "diagnostic":
            stress.append(row)
        else:
            raise ValueError("Expected evaluations and linked diagnostics")

    # Validate both rectangular comparisons, including distinct origins,
    # equal selection denominators within each partition and complete arms.
    result = select(primary, limits)
    diagnostic = select(stress, limits)
    if (
        result["options"].keys() != diagnostic["options"].keys()
        or result["origins"] != diagnostic["origins"]
        or {r.scope.partition for r in primary} & {r.scope.partition for r in stress}
        or {r.evidence for r in primary} & {r.evidence for r in stress}
    ):
        raise ValueError("Unpaired stress comparison")
    sources = {(r.scope.origin, r.configuration): r for r in primary}
    for other in stress:
        base = sources[other.scope.origin, other.configuration]
        if (
            not base.preregistration
            or base.preregistration != other.preregistration
            or base.configuration_sha256 != other.configuration_sha256
            or base.evaluator != other.evaluator
            or _target(base) != _target(other)
            or base.scope.dataset != other.scope.dataset
            or base.scope.universe != other.scope.universe
        ):
            raise ValueError("Incompatible stress evidence")

    costs = []
    for name, option in result["options"].items():
        extra = diagnostic["options"][name]
        option["stress_records"] = extra["records"]
        option["stress_total_ms"] = extra["total_ms"]
        # A diagnostic can only veto an existing alternative. Its lack of
        # independence is expected and cannot replace a missing evaluation.
        for origin, issues in extra["rejected"].items():
            veto = [f"stress.{x}" for x in issues if x != "no_independent_evaluation"]
            if veto:
                option["rejected"].setdefault(origin, []).extend(veto)
        if not option["rejected"]:
            costs.append((option["total_ms"], name))

    result["evaluation_choice"] = result["choice"]
    result["promotion"] = False
    if result["choice"] is not None:
        result["choice"] = min(costs)[1] if costs else None
        if not costs:
            result["reason"] = "stress_veto"
    return result


def select_for_transfer(rows, limits: SelectionLimits):
    """Keep a stress choice only if it survives withholding each whole origin.

    The omitted application and its diagnostic must never affect the ranking
    of its peers. Report the cost of the held workload separately, even when
    an otherwise successful recommendation was more expensive than necessary.
    """
    rows = list(rows)
    result = select_with_stress(rows, limits)
    candidate = result["choice"]
    folds = {}
    result.update(stress_choice=candidate, transfer=folds)
    if len(result["origins"]) < 3:
        result.update(choice=None, reason="insufficient_transfer_origins")
        return result

    # Each rejection in the complete matrix is specific to one origin.
    # Use these gates only for scoring, never to filter the training set.
    timings = {
        (r.scope.origin, r.configuration): r.resources.total_ms if r.resources else None
        for r in rows
        if r.scope.split == "evaluation"
    }
    for held in result["origins"]:
        peers = select_with_stress((r for r in rows if r.scope.origin != held), limits)
        name = peers["choice"]
        allowed = [
            (timings[held, key], key)
            for key, option in result["options"].items()
            if held not in option["rejected"]
        ]
        best_ms, best = min(allowed, default=(None, None))
        issues = result["options"][name]["rejected"].get(held, []) if name else []
        if name is None:
            outcome = "missed" if allowed else "defer"
        else:
            outcome = "fail" if issues else "pass"
        folds[held] = {
            "choice": name,
            "reason": peers["reason"],
            "outcome": outcome,
            "issues": issues,
            "held_ms": timings[held, name] if name else None,
            "fastest_eligible": best,
            "fastest_ms": best_ms,
            "excess_ms": timings[held, name] - best_ms if outcome == "pass" else None,
        }
    if candidate is not None:
        if any(f["outcome"] != "pass" for f in folds.values()):
            result.update(choice=None, reason="transfer_failure")
        elif any(f["choice"] != candidate for f in folds.values()):
            result.update(choice=None, reason="unstable_choice")
    return result


def report(paths, *, selection=None, stress=False, transfer=False):
    rows = [read_record(path) for path in paths]
    if not rows or len(rows) != len({row.key for row in rows}):
        raise ValueError("Missing or repeated experiment")
    response = {"experiments": [row.summary() for row in rows]}
    if transfer:
        response["selection"] = select_for_transfer(
            rows, SelectionLimits.model_validate(selection)
        )
    elif selection is not None or stress:
        choose = select_with_stress if stress else select
        response["selection"] = choose(rows, SelectionLimits.model_validate(selection))
    elif len(rows) > 1:
        response["review"] = review(zip(rows[::2], rows[1::2], strict=True))
    return response
