"""Experimental escalation for a review queue. Never edits the supplied entries."""

import time

from .orphan_links import proposals, reconcile

SIZE = 48
TRIGGER = 36


async def selective(encode, deadline):
    """encode(capability) must preserve both ordered input lists for this job."""
    if not time.monotonic() < deadline:
        raise TimeoutError("Review deadline reached")
    primary = await encode("embed_code")
    if (
        primary.ndim != 2
        or primary.shape[0] != SIZE
        or primary.shape[1] not in (36, SIZE)
    ):
        raise ValueError(
            "This diagnostic requires 48 descriptions and 36 or 48 snippets"
        )
    first = proposals(primary, deadline)
    if len(first) >= TRIGGER:
        return {
            "links": first,
            "review": [i for i in range(SIZE) if i not in first],
            "conflicts": [],
            "primary": len(first),
            "escalated": False,
        }
    if not time.monotonic() < deadline:
        raise TimeoutError("Review deadline reached")
    second = await encode("embed")
    combined = reconcile(primary, second, deadline)
    return {**combined, "primary": len(first), "escalated": True}
