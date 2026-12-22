"""Preserve leading candidates of each provider within a shared review limit."""

from examples.semantic_index import combine


def reserve(rankings, *, size, limit=8):
    """Keep up to floor(limit / providers) from each list, then fill by fusion.

    Membership can change. Preserve the relative order of fused leaders
    and append any additional protected candidates.
    """
    fused = combine(rankings, size=size, limit=limit)
    quota = limit // len(rankings)
    fixed = {i for ranking in rankings.values() for i in ranking[:quota]}
    selected = set(fixed)
    for i in fused:
        if len(selected) == limit:
            break
        selected.add(i)
    # Any protected candidates outside the truncated fusion have lower scores.
    # Preserve the fused prefix. Order remaining candidates by position in the
    # best contributing list, then stable corpus order.
    remaining = selected.difference(fused)
    return [i for i in fused if i in selected] + sorted(
        remaining,
        key=lambda i: (min(row.index(i) for row in rankings.values() if i in row), i),
    )
