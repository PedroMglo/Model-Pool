"""Shortlist an original candidate index for human reading, without another model."""

import math


def shortlist(top, votes, *, rule="supported"):
    """Use tied_first and ranking ranks in original candidate order.

    The result is a reading suggestion only. Agreement cannot verify a claim.
    """
    if rule not in ("unique", "supported", "unanimous"):
        raise ValueError("Unknown rule")
    if len(top) != 1 or not votes:
        return None
    index = top[0]
    if type(index) is not int or not 0 <= index < len(votes):
        raise ValueError("Invalid candidate")
    voters = set()
    leaders = {}
    for i, row in enumerate(votes):
        for source, position in row.items():
            if (
                not isinstance(source, str)
                or not source
                or type(position) not in (int, float)
                or not 1 <= position <= len(votes)
                or not math.isfinite(position)
            ):
                raise ValueError("Invalid rank")
            voters.add(source)
            if position == 1:
                if source in leaders:
                    raise ValueError("Duplicate first rank")
                leaders[source] = i
    if not votes[index]:
        return None
    if rule == "unique":
        return index
    agreed = sum(i == index for i in leaders.values())
    return (
        index
        if agreed >= 2 and (rule == "supported" or agreed == len(voters))
        else None
    )
