"""Flag possible literal conflicts for a human reviewing aligned messages."""

import re
from collections import Counter

# Compare standalone codes only. Do not interpret version numbers, compare
# numeric magnitudes or claim that a translated acronym is necessarily wrong.
_CODE = re.compile(r"\b[A-Z]{2,}[0-9]*\b")
_NUMBER = re.compile(r"\b[0-9]+\b")


def conflicts(source: str, candidate: str) -> tuple[str, ...]:
    """Report differences, never expose text or certify an unflagged pair."""
    reasons = []
    for label, pattern in (("code", _CODE), ("number", _NUMBER)):
        left = Counter(pattern.findall(source))
        right = Counter(pattern.findall(candidate))
        if left and right and left != right:
            reasons.append(label)
    return tuple(reasons)
