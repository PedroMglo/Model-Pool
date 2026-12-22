"""Experimental consumer of two centered alignments on identical ordered lists.

Coordinates are zero-based. Only invoke the reviewer via the callback if the
first pass has support but leaves room. A refused review supplies no links.
The separation is a geometric margin, not calibrated confidence.
"""

from collections.abc import Callable, Iterable
from math import isfinite

Link = tuple[int, int]
Review = Callable[[], Iterable[tuple[int, int, float]]]


def recover(
    shape: tuple[int, int],
    primary: Iterable[Link],
    review: Review,
    *,
    minimum: float = 0.45,
) -> list[Link]:
    if len(shape) != 2 or any(type(n) is not int or n <= 0 for n in shape):
        raise ValueError("Invalid dimensions")
    if type(minimum) not in (int, float) or not 0 <= minimum <= 1:
        raise ValueError("Invalid minimum")

    def check(pairs):
        rows, cols = set(), set()
        for i, j in pairs:
            if (
                type(i) is not int
                or type(j) is not int
                or not (0 <= i < shape[0] and 0 <= j < shape[1])
                or i in rows
                or j in cols
            ):
                raise ValueError("Expected one-to-one alignment")
            rows.add(i)
            cols.add(j)
        return rows, cols

    base = [(i, j) for i, j in primary]
    rows, cols = check(base)
    if not base or len(base) == min(shape):
        return sorted(base)
    extra = list(review())
    check((i, j) for i, j, _ in extra)
    for i, j, gap in extra:
        if type(gap) not in (int, float) or not isfinite(gap) or not 0 <= gap <= 1:
            raise ValueError("Invalid separation")
        if gap >= minimum and i not in rows and j not in cols:
            base.append((i, j))
    return sorted(base)
