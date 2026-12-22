"""One-to-one suggestions for matching ASR excerpts to same-language transcripts.

The rows must correspond to whole excerpts on both sides. No labels or timings are
used. Neither word overlap nor agreement certifies identity. Keep human review.
"""

import itertools
import re
import unicodedata
from fractions import Fraction


def bigrams(text):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())
    return set(itertools.pairwise(words))


def unique_max(row):
    best = max(row)
    return row.index(best) if best > 0 and row.count(best) == 1 else None


def evidence(left, right):
    if not left or not right or len(left) * len(right) > 16384:
        raise ValueError("Empty or excessive comparison")
    a, b = ([bigrams(s) for s in lines] for lines in (left, right))
    counts = [[len(x & y) for y in b] for x in a]
    scores = [
        [Fraction(2 * n, len(a[i]) + len(b[j]) or 1) for j, n in enumerate(row)]
        for i, row in enumerate(counts)
    ]
    forward = [unique_max(row) for row in scores]
    backward = [unique_max(col) for col in zip(*scores, strict=True)]
    mutual = {
        (i, j) for i, j in enumerate(forward) if j is not None and backward[j] == i
    }
    weak, strong = set(), set()
    for i, row in enumerate(counts):
        for j, n in enumerate(row):
            if n >= 2 and scores[i][j] >= Fraction(8, 100):
                weak.add((i, j))
            if n >= 3 and scores[i][j] >= Fraction(16, 100):
                strong.add((i, j))
    return mutual, weak, strong


def extend(confirmed, candidates):
    left = {i for i, _ in confirmed}
    right = {j for _, j in confirmed}
    return confirmed | {
        (i, j) for i, j in candidates if i not in left and j not in right
    }


def review(left, right, e5, mini):
    """Accept only valid one-to-one input sets. Return alternatives for offline audit."""
    for pairs in (e5, mini):
        if not (
            len(pairs) == len({i for i, _ in pairs}) == len({j for _, j in pairs})
            and all(0 <= i < len(left) and 0 <= j < len(right) for i, j in pairs)
        ):
            raise ValueError("Invalid proposal")
    lexical, weak, strong = evidence(left, right)
    anchors = lexical & strong
    both = e5 & mini
    return {
        "lexical": lexical,
        "weak": lexical & weak,
        "strong": anchors,
        "e5": e5,
        "mini": mini,
        "agreement": both,
        "supported_e5": e5 & weak,
        "supported_mini": mini & weak,
        "supported_agreement": both & weak,
        "extend_e5": extend(anchors, e5 & weak),
        "extend_mini": extend(anchors, mini & weak),
        "review": extend(anchors, both & weak),
    }
