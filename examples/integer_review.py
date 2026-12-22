"""Veto changes to a single explicit integer when both sides use plain digits."""

import re

_SIMPLE = re.compile(r"(?<![\w/.,+\-−])[1-9][0-9]{0,5}(?![\w/-]|[.,][0-9])")


def plain_value(text):
    if len(re.findall(r"\d+", text)) != 1:
        return None
    match = _SIMPLE.search(text)
    return int(match[0]) if match else None


def review(left, right, links):
    """For review only. No inference about dates, written-out numbers, or units."""
    kept = []
    conflicts = []
    checked = 0
    seen = [set(), set()]
    for i, j in links:
        for index, col, taken in ((i, left, seen[0]), (j, right, seen[1])):
            if type(index) is not int or not 0 <= index < len(col) or index in taken:
                raise ValueError("Invalid pair or reused line")
            taken.add(index)
        a, b = plain_value(left[i]), plain_value(right[j])
        if a is not None and b is not None:
            checked += 1
            if a != b:
                conflicts.append([i, j])
                continue
        kept.append([i, j])
    return {"kept": kept, "conflicts": conflicts, "checked": checked}
