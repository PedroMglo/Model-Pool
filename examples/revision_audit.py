"""Join ordered MCP text results for a pair of line-oriented UTF-8 releases.

Feed each part to compare, then send its right side to count and literal.
Keep the same search term in all parts. Offsets in the merged report are
one-based, as in MCP. Edits are valid per part, not globally minimal.
"""

from math import ceil


def sections(before, after, *, limit=85000):
    """Bound each side without dropping lines, inventing rows or re-encoding text."""
    if type(limit) is not int or not 1 <= limit <= 100000:
        raise ValueError("Invalid character budget")
    tables = [text.splitlines(keepends=True) for text in (before, after)]
    for lines in tables:
        if not lines or any(
            not row.endswith("\n")
            or "\r" in row
            or row.startswith("\ufeff")
            or len(row) > limit
            for row in lines
        ):
            raise ValueError("Require complete LF lines without BOM")
    n = max(
        max(ceil(sum(map(len, lines)) / limit), ceil(len(lines) / 5000))
        for lines in tables
    )
    maximum = min(map(len, tables))
    while n <= maximum:
        parts = [
            tuple("".join(t[i * len(t) // n : (i + 1) * len(t) // n]) for t in tables)
            for i in range(n)
        ]
        if all(
            len(side) <= limit and side.strip() and len(side.splitlines()) <= 5000
            for chunk in parts
            for side in chunk
        ):
            return parts
        if n == maximum:
            break
        n = min(maximum, n * 2)
    raise ValueError("Cannot partition both inputs with proportional splits")


def combine(parts, results):
    """Require one complete report in input order for each part."""
    if not parts:
        raise ValueError("Missing inputs")
    stats = {"characters": 0, "lines": 0, "words": 0}
    offsets = {"before": 0, "after": 0}
    locations = []
    changes = []
    for i, ((left, right), report) in enumerate(zip(parts, results, strict=True)):
        if report["index"] != i:
            raise ValueError("Missing or reordered part")
        for key in stats:
            value = report["count"][key]
            if type(value) is not int or value < 0:
                raise ValueError("Invalid count")
            stats[key] += value
        found, delta = report["literal"], report["compare"]
        for item, field in ((found, "matches"), (delta, "changes")):
            if item["truncated"] or item["count"] != len(item[field]):
                raise ValueError("Incomplete result")
        locations.extend(
            {**hit, "line": hit["line"] + offsets["after"]} for hit in found["matches"]
        )
        for edit in delta["changes"]:
            changes.append(
                {
                    "kind": edit["kind"],
                    **{
                        k: {**edit[k], "line": edit[k]["line"] + v}
                        for k, v in offsets.items()
                    },
                }
            )
        offsets["before"] += left.count("\n")
        offsets["after"] += right.count("\n")
    return {"count": stats, "matches": locations, "changes": changes}
