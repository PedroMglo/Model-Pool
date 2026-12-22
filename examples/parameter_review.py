"""Cross-check proposed documentation links using separately supplied parameter lists.

Only review suggestions. A parameter match can be ambiguous or outdated.
Never import a candidate module or execute the code under review.
"""

import ast
import re
import time
from collections import Counter

from examples.orphan_links import check_texts, proposals


def parameters(doc):
    """Read only the NumPy-style Parameters section, ignoring prose and examples."""
    lines = doc.splitlines()
    result = set()
    active = False
    for i, line in enumerate(lines):
        if i + 1 < len(lines) and re.fullmatch(r"-{3,}\s*", lines[i + 1]):
            if active:
                break
            active = line.strip() == "Parameters"
            continue
        if not active or not line or line[0].isspace():
            continue
        names, sep, _ = line.partition(":")
        if sep:
            items = [part.strip().lstrip("*") for part in names.split(",")]
            if all(x.isidentifier() for x in items):
                result.update(items)
    return sorted(result - {"self", "cls"})


def signature(code):
    nodes = ast.parse(code).body
    if len(nodes) != 1 or not isinstance(
        nodes[0], (ast.FunctionDef, ast.AsyncFunctionDef)
    ):
        raise ValueError("Expected one Python function")
    a = nodes[0].args
    return {
        p.arg for p in (*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg) if p
    } - {"self", "cls"}


def support(names, codes):
    """Return possible candidates and unique, unopposed signature matches."""
    check_texts(codes)
    actual = [signature(c) for c in codes]
    possible = []
    for group in names:
        if not isinstance(group, (list, tuple)) or any(
            not isinstance(p, str) or not p.isidentifier() for p in group
        ):
            raise ValueError("Invalid parameter list")
        possible.append([j for j, s in enumerate(actual) if set(group) <= s])
    counts = Counter(opts[0] for opts in possible if len(opts) == 1)
    unique = {
        i: opts[0]
        for i, opts in enumerate(possible)
        if len(opts) == 1 and counts[opts[0]] == 1
    }
    return possible, unique


async def review(encode, names, codes, deadline):
    """Require independent signature support or a second model, veto contradictions."""

    def check():
        if time.monotonic() >= deadline:
            raise TimeoutError("Review deadline reached")

    check()
    possible, unique = support(names, codes)

    async def links(cap):
        check()
        matrix = await encode(cap)
        if matrix.shape != (len(names), len(codes)):
            raise ValueError("Population changed")
        return proposals(matrix, deadline)

    first = await links("embed_code")
    direct = {i: j for i, j in first.items() if unique.get(i) == j}
    rejected = {i for i, j in first.items() if j not in possible[i]}
    pending = set(first) - set(direct) - rejected
    second = await links("embed") if pending else {}
    confirmed = {i: first[i] for i in pending if second.get(i) == first[i]}
    kept = direct | confirmed
    check()
    return {
        "links": kept,
        "structural": sorted(direct),
        "veto": sorted(rejected),
        "escalated": sorted(pending),
        "confirmed": sorted(confirmed),
        "review": [i for i in range(len(names)) if i not in kept],
    }
