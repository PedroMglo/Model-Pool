"""Plan a review queue offline from aggregate, paired population records."""

from model_pool_mcp.open_set import open_set


def choose(pairs, *, supported, unsupported, error_cost):
    """Select a review rule for a projected mix. Never execute or approve it.

    All candidates must have faced the same cases. Project their conditional
    rates, require 98% precision and minimize loss against always withholding.
    The input restricts the available rules. Inference time is not a loss unit.
    """
    if any(type(x) is not int or x < 0 for x in (supported, unsupported, error_cost)):
        raise ValueError("Invalid projected counts or price")
    if not supported + unsupported:
        raise ValueError("Empty population")
    context = None
    seen = set()
    best = None
    for known, outside in pairs:
        if known.scope.channel not in ("reference", "joint"):
            raise ValueError("Expected consumer review rules")
        report = open_set(known, outside, error_cost)
        identity = (
            known.scope.model_copy(update={"channel": "joint"}),
            outside.scope.partition,
            known.engine,
            known.evaluator,
            known.evidence,
            known.preregistration,
        )
        if context is not None and context != identity:
            raise ValueError("Incompatible evidence")
        context = identity
        if known.configuration in seen:
            raise ValueError("Duplicate rule")
        seen.add(known.configuration)
        # Compare integer numerators under one common denominator n*m.
        s = report["supported"]
        f = report["unsupported"]["false"]
        n, m = known.cases, outside.cases
        correct = s["correct"] * m * supported
        errors = s["wrong"] * m * supported + f * n * unsupported
        loss = error_cost * errors + s["withheld"] * m * supported
        total = correct + errors
        if not total or 100 * correct < 98 * total or loss >= supported * n * m:
            continue
        order = (loss, errors, -correct, known.configuration)
        if best is None or order < best[0]:
            best = (
                order,
                {
                    "rule": known.configuration,
                    "projected_precision": correct / total,
                    "projected_coverage": total / ((supported + unsupported) * n * m),
                    "projected_loss": loss / (n * m),
                },
            )
    if not seen:
        raise ValueError("No rules supplied")
    if best is None:
        return {
            "rule": None,
            "projected_precision": None,
            "projected_coverage": 0.0,
            "projected_loss": supported,
        }
    return best[1]
