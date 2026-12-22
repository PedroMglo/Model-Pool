"""Necessary conditions for a unanimous prefix of fused rankings."""

from collections import Counter

from .contracts import ReservedCheck, UnanimityCheck
from .native import require


def check_reservations(spec: ReservedCheck):
    # Each supplied item is irrevocably selected under this quota. Further
    # votes can change order but cannot remove a protected disagreement.
    prefixes = {i for entry in spec.lists for i in entry.positions}
    reason = None
    if spec.size < spec.limit:
        reason = "small_corpus"
    elif len(set(spec.protected_groups)) > 1:
        reason = "protected_conflict"
    return {
        "method": "reserved_unanimity",
        "scope": spec.lists[0].scope,
        "source": "consumer",
        "quota": spec.limit // spec.total_lists,
        "limit": spec.limit,
        "remaining": spec.total_lists - len(spec.lists),
        "protected_count": len(prefixes),
        "participants": [f"list_{i:02d}" for i in range(len(spec.lists))],
        "skipped": [],
        "skip_remaining": reason is not None,
        "reason": reason,
        "limitations": [
            "Only for a full unanimous reserved shortlist with fixed groups, list count and quota. No category prediction."
        ],
    }


def validate_reservations(spec: ReservedCheck, result):
    # Reconstruct the mandatory members by index, including repeated positions.
    members = {}
    offset = 0
    for ranking in spec.lists:
        for index in ranking.positions:
            members[index] = spec.protected_groups[offset]
            offset += 1
    conflict = any(g != spec.protected_groups[0] for g in members.values())
    reason = "protected_conflict" if conflict else None
    if spec.limit > spec.size:
        reason = "small_corpus"
    counts = {
        "remaining": spec.total_lists - len(spec.lists),
        "limit": spec.limit,
        "quota": spec.limit // spec.total_lists,
        "protected_count": len(members),
    }
    require(
        result.get("method") == "reserved_unanimity"
        and result.get("scope") == spec.lists[0].scope
        and result.get("source") == "consumer"
        and all(
            type(result.get(k)) is int and result[k] == v for k, v in counts.items()
        )
        and result.get("participants")
        == [f"list_{i:02d}" for i in range(len(spec.lists))]
        and result.get("skipped") == []
        and "reason" in result
        and result["reason"] == reason
        and result.get("skip_remaining") is (reason is not None)
        and "ranking" not in result,
        "invalid_output",
    )


def assess(spec: UnanimityCheck):
    groups = spec.unanimity_groups
    counts = Counter(groups)
    # A rival at position r keeps at least its single-list score. Only the
    # first r positions of the other list can tie or beat it without overlap.
    # Credit every known occurrence, even a duplicate or conflicting example.
    # An unseen group can only displace the very first item by tying it.
    unseen = spec.size - len(groups)
    maximum = min(spec.size, spec.limit) if not groups else min(unseen, 1)
    for group, count in counts.items():
        rival = next((i for i, g in enumerate(groups, 1) if g != group), spec.limit)
        maximum = max(maximum, min(spec.limit, count + min(rival, unseen)))
    return {
        "method": "unanimity_bound",
        "scope": spec.lists[0].scope,
        "source": "consumer",
        "quota": 0,
        "participants": ["list_00"],
        "skipped": [],
        "limit": spec.limit,
        "prefix_upper_bound": maximum,
        "skip_second": maximum < spec.limit,
        "limitations": [
            "Only for a full unanimous prefix of two unreserved RRF lists with consistent groups. No label prediction."
        ],
    }


def validate_bound(spec: UnanimityCheck, result):
    # Independently enumerate the prefix length a label could possibly fill.
    # For a prefix of k with c known members, k-c positions must be unseen.
    # Hence every known position strictly before rank k-c must have that label.
    groups = spec.unanimity_groups
    ceiling = min(spec.limit, spec.size)
    for length in range(ceiling, 0, -1):
        for label in {*groups, None}:
            needed = max(0, length - groups.count(label))
            if needed <= spec.size - len(groups) and all(
                g == label for g in groups[: max(0, needed - 1)]
            ):
                break
        else:
            continue
        break
    require(
        result.get("method") == "unanimity_bound"
        and result.get("scope") == spec.lists[0].scope
        and result.get("source") == "consumer"
        and result.get("participants") == ["list_00"]
        and result.get("skipped") == []
        and result.get("quota") == 0
        and result.get("limit") == spec.limit
        and type(result.get("prefix_upper_bound")) is int
        and result["prefix_upper_bound"] == length
        and result.get("skip_second") is (length < spec.limit)
        and "ranking" not in result,
        "invalid_output",
    )
