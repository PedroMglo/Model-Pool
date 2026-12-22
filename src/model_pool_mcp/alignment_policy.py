"""Experimental price limits derived from offline, aggregate calibration."""

import hashlib
import json
from importlib.resources import files

from .native import require

PROFILE_SHA256 = "98936b4b1f064b8242a9af10ba6e515ced6499d01f757a0d1b29faf39f2a80ca"


def selection(price, guard=None):
    """Keep calibration identity and reasons visible even in a dry run."""
    raw = files("model_pool_mcp").joinpath("alignment_profile.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PROFILE_SHA256, "invalid_config")
    profile = json.loads(raw)
    limits = profile["max_error_cost"]
    require(
        profile["version"] == 1
        and profile["status"] == "experimental"
        and set(limits)
        == {"consensus", "anchor", "assignment", "corroborated", "center_only"}
        and limits["center_only"] == 0
        and all(type(v) is int and v >= 0 for v in limits.values()),
        "invalid_config",
    )
    result = {
        "profile": PROFILE_SHA256,
        "status": profile["status"],
        "scope": profile["scope"],
        "encoders": profile["encoders"],
        "error_cost": price,
        "max_error_cost": limits,
        "eligible": [k for k, value in limits.items() if price <= value],
        "excluded": {
            k: "error_cost" if value else "precision"
            for k, value in limits.items()
            if price > value
        },
    }
    if guard is not None:
        require(guard in ("overlap", "margin"), "invalid_config")
        result["guard"] = {
            "name": guard,
            "minimum_pairs": 3,
            "longer_list_divisor": 8,
            "minimum_centered": 0.01,
            "secondary_floor": 0.5,
        }
        if guard == "margin":
            result["guard"].update(
                minimum_primary_margin=0.01,
                minimum_secondary_contrast=0.12,
                calibration="bc1af385e9461d575cb0046104dedbbf9b5cdf16f6a38ee22a25890a333599bd",
            )
    return result


def required_support(guard, left, right):
    divisor = guard["longer_list_divisor"]
    return max(guard["minimum_pairs"], (max(left, right) + divisor - 1) // divisor)


def _supported(first, second, accepted, guard):
    """Only remove links. A veto must never release a competing endpoint."""
    from .search import _best_passage, _centered

    centered = _centered(first)
    return {
        (i, j): tier
        for (i, j), tier in accepted.items()
        if centered[i][j] >= guard["minimum_centered"]
        or (_best_passage(first[i]) == j and second[i][j] >= guard["secondary_floor"])
    }


def _separated(first, second, accepted, guard):
    """Measure competition against the original lists, including vetoed pairs."""
    from .search import _centered

    contrast = _centered(second)
    evidence = {}
    for i, j in accepted:
        rival = max(
            max(v for col, v in enumerate(first[i]) if col != j),
            max(row[j] for index, row in enumerate(first) if index != i),
        )
        margin = first[i][j] - rival
        if (
            margin >= guard["minimum_primary_margin"]
            or contrast[i][j] >= guard["minimum_secondary_contrast"]
        ):
            evidence[i, j] = {
                "primary_margin": margin,
                "secondary_contrast": contrast[i][j],
            }
    return evidence


def select_pairs(first, second, mean, policy, check):
    """Reserve all conflicting endpoints before any filtering by price."""
    from .assignment import assignment_gaps
    from .search import _assignment_weights, _cascade_pairs, _reciprocal

    allowed = set(policy["eligible"])
    common = _reciprocal(first, True) & _reciprocal(second, True)
    guard = policy.get("guard")
    support = {}
    if guard:
        minimum = required_support(guard, len(first), len(first[0]))
        require(len(common) >= minimum, "insufficient_alignment_support")
        support = {"required": minimum, "observed": len(common)}
    accepted = {p: "consensus" for p in common if "consensus" in allowed}
    gaps = {}
    need_global = bool(allowed & {"assignment", "corroborated"})
    if need_global:
        gaps = assignment_gaps(_assignment_weights(mean), check)
    anchors, assigned, conflicts = _cascade_pairs(first, second, mean, assignment=gaps)
    require(common <= anchors, "invalid_assignment")
    if "anchor" in allowed:
        accepted.update({p: "anchor" for p in anchors - common})
    if "assignment" in allowed:
        accepted.update({p: "assignment" for p in assigned})
    if "corroborated" in allowed:
        _, centered, _ = _cascade_pairs(first, second, mean)
        reserved = anchors | assigned
        left = {i for i, _ in reserved}
        right = {j for _, j in reserved}
        # Centering the mean uses both model spaces. Restore a link only
        # when the primary encoder also chose it in both directions.
        for i, j in centered & _reciprocal(first):
            if i not in left and j not in right:
                accepted[i, j] = "corroborated"
    if guard:
        before = len(accepted)
        accepted = _supported(first, second, accepted, guard)
        if guard["name"] == "margin":
            proof = _separated(first, second, accepted, guard)
            support["margin_rejected"] = len(accepted) - len(proof)
            support["separation"] = [
                {"source_index": i, "target_index": j, **proof[i, j]}
                for i, j in sorted(proof)
            ]
            accepted = {p: accepted[p] for p in proof}
        support["rejected"] = before - len(accepted)
    require(
        len({i for i, _ in accepted}) == len({j for _, j in accepted}) == len(accepted),
        "invalid_assignment",
    )
    return (
        accepted,
        gaps,
        {
            "assignment_evaluated": need_global,
            **({"support": support} if guard else {}),
            "conflicts": conflicts,
            "accepted": {
                k: sum(v == k for v in accepted.values()) for k in policy["eligible"]
            },
        },
    )
