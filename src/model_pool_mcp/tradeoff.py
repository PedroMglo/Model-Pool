"""Price reductions in a declared mean loss against observed offline latency."""

import math
from typing import Annotated

from pydantic import Field

from .qualification import Label, SelectionLimits, read_record, select_with_stress


class TradeoffLimits(SelectionLimits):
    mean_loss_metric: Label
    ms_per_loss_unit: Annotated[float, Field(gt=0, allow_inf_nan=False)]


def _finite(value):
    if not math.isfinite(value):
        raise ValueError("Invalid loss conversion")
    return value


def _compare(reference, row, price):
    saved = _finite((reference.score - row.score) * row.cases)
    extra = row.resources.total_ms - reference.resources.total_ms
    benefit = _finite(_finite(saved * price) - extra)
    return {
        "cases": row.cases,
        "loss_saved": saved,
        "extra_ms": extra,
        "net_ms": benefit,
        "acceptable": saved >= 0 and benefit >= 0,
    }


def tradeoff(rows, limits: TradeoffLimits):
    """Diagnostics veto options but do not add workload or count as replications."""
    rows = list(rows)
    result = select_with_stress(rows, limits)
    if (
        result["metric"] != limits.mean_loss_metric
        or result["direction"] != "min"
        or limits.score_limit < 0
        or any(row.score is not None and row.score < 0 for row in rows)
    ):
        raise ValueError("Expected the declared nonnegative mean loss")
    fastest = result["choice"]
    result["fastest_choice"] = fastest
    if fastest is None:
        return result

    indexed = {(r.configuration, r.scope.origin, r.scope.split): r for r in rows}
    ranking = []
    for name, option in result["options"].items():
        if option["rejected"]:
            continue
        paired = {}
        for origin in result["origins"]:
            paired[origin] = {
                split: _compare(
                    indexed[fastest, origin, split],
                    indexed[name, origin, split],
                    limits.ms_per_loss_unit,
                )
                for split in ("evaluation", "diagnostic")
            }
        option["vs_fastest"] = paired
        vetoes = {
            origin: [split for split, delta in views.items() if not delta["acceptable"]]
            for origin, views in paired.items()
        }
        option["tradeoff_veto"] = {k: v for k, v in vetoes.items() if v}
        try:
            net = math.fsum(v["evaluation"]["net_ms"] for v in paired.values())
        except OverflowError:
            raise ValueError("Unrepresentable net benefit") from None
        option["net_ms"] = net
        if not option["tradeoff_veto"]:
            # Retain the cheapest passing option when benefits tie.
            ranking.append((-net, option["total_ms"], name))
    result["choice"] = min(ranking)[-1]
    return result


def tradeoff_report(paths, limits):
    rows = [read_record(path) for path in paths]
    return {
        "experiments": [r.summary() for r in rows],
        "selection": tradeoff(rows, TradeoffLimits.model_validate(limits)),
    }
