"""Evaluate review proposals when some requests have no supported answer."""

from .qualification import Experiment, read_record


def _check_pair(known, outside):
    # The producer attests disjoint membership. Aggregate counts alone can
    # establish consistency of the partition sizes, not actual membership.
    a, b = known.scope, outside.scope
    if (
        not known.preregistration
        or any(
            getattr(known, k) != getattr(outside, k)
            for k in (
                "configuration",
                "configuration_sha256",
                "engine",
                "evidence",
                "evaluator",
                "preregistration",
            )
        )
        or a.partition == b.partition
        or a.model_copy(update={"partition": b.partition, "eligible": b.eligible}) != b
        or known.cases != a.eligible
        or outside.cases != b.eligible
        or known.cases + outside.cases != a.universe
    ):
        raise ValueError("Incompatible populations")
    d = known.decisions
    if (
        known.direction != "min"
        or outside.direction != "min"
        or known.metric != "loss_per_source_10"
        or d is None
        or d.failures
        or known.score
        != (10 * (d.accepted - d.correct) + known.cases - d.accepted) / known.cases
        or outside.metric != "unsupported_false_rate"
        or outside.decisions is not None
        or outside.score is None
        or not 0 <= outside.score <= 1
    ):
        raise ValueError("Expected complete supported loss and unsupported false rate")

    # A rounded published percentage cannot stand in for the raw count.
    rate = outside.score
    n = outside.cases
    numerator, denominator = rate.as_integer_ratio()
    count = (numerator * n + denominator // 2) // denominator
    if (
        count / n != rate
        or (count and (count - 1) / n == rate)
        or (count < n and (count + 1) / n == rate)
    ):
        raise ValueError("Ambiguous or fractional count")
    return count


def open_set(known: Experiment, outside: Experiment, error_cost: int):
    """Stress the observed precision under fixed conditional response rates."""
    if type(error_cost) is not int or error_cost < 0:
        raise ValueError("Expected a non-negative integer cost")
    false = _check_pair(known, outside)
    n, m = known.cases, outside.cases
    d = known.decisions
    accepted = d.accepted + false
    omitted = n - d.accepted
    errors = accepted - d.correct

    # At unsupported share p the precision target requires
    # (1-p)*margin >= p*penalty. An empty set of proposals never qualifies.
    margin = (100 * d.correct - 98 * d.accepted) * m
    penalty = 98 * false * n
    limit = None
    if d.accepted and margin >= 0:
        limit = margin / (margin + penalty) if penalty else 1.0

    def precision(percent):
        support = (100 - percent) * m
        proposals = support * d.accepted + percent * n * false
        return support * d.correct / proposals if proposals else None

    return {
        "mode": "offline_only",
        "records": [known.key, outside.key],
        "supported": {
            "cases": n,
            "correct": d.correct,
            "wrong": d.accepted - d.correct,
            "withheld": omitted,
            "precision": d.precision,
            "coverage": d.accepted / n,
        },
        "unsupported": {
            "cases": m,
            "false": false,
            "withheld": m - false,
            "false_rate": false / m,
        },
        "pooled": {
            "cases": n + m,
            "proposed": accepted,
            "correct": d.correct,
            "wrong": errors,
            "precision": d.correct / accepted if accepted else None,
            "coverage": accepted / (n + m),
            "observed_precision_ge_98": accepted > 0
            and 100 * d.correct >= 98 * accepted,
        },
        "loss": {
            "error_cost": error_cost,
            "omission_cost": 1,
            "total": error_cost * errors + omitted,
        },
        "sensitivity": {
            "assumption": "fixed_conditional_rates",
            "precision_by_unsupported_percent": {
                str(p): precision(p) for p in (0, 1, 5, 10, 20, 40)
            },
            "unsupported_share_supremum_at_98": limit,
        },
    }


def open_set_report(paths, error_cost):
    if len(paths) != 2:
        raise ValueError("Expected a supported and an unsupported record")
    return open_set(read_record(paths[0]), read_record(paths[1]), error_cost)
