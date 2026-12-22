"""Consumer-side reciprocal matching with a competing no-match score."""

from math import exp, fsum, isfinite


def combine(matrices, share):
    """Blend cosines, never coordinates. Scales are specific to this experiment."""
    if type(share) is not int or not 0 <= share <= 100:
        raise ValueError("Invalid weight")
    first, second = "e5-small", "paraphrase-minilm"
    active = [(first, share, 0.8, 3), (second, 100 - share, 0.45, 1)]
    parts = []
    shape = None
    for name, weight, origin, scale in active:
        if not weight:
            continue
        matrix = matrices[name]
        dims = len(matrix), len(matrix[0]) if matrix else 0
        if not 2 <= min(dims) <= max(dims) <= 128 or shape and dims != shape:
            raise ValueError("Invalid dimensions")
        shape = dims
        if any(
            len(row) != dims[1]
            or any(type(x) not in (int, float) or not -1 <= x <= 1 for x in row)
            for row in matrix
        ):
            raise ValueError("Expected finite cosines")
        parts.append(
            [[(x - origin) * scale * weight / 100 for x in row] for row in matrix]
        )
    return [
        [fsum(values) for values in zip(*rows, strict=True)]
        for rows in zip(*parts, strict=True)
    ]


def winners(rows, temperature, null):
    for row in rows:
        top = max(row)
        if top <= null or sum(top - x <= 1e-12 for x in row) != 1:
            yield None
            continue
        mass = exp((null - top) / temperature) + fsum(
            exp((x - top) / temperature) for x in row
        )
        yield row.index(top), 1 / mass


def strengths(scores, temperature, null):
    """Product of directional shares. A ranking statistic, not calibrated precision."""
    if not isfinite(temperature) or temperature <= 0 or not isfinite(null):
        raise ValueError("Invalid scale")
    backward = list(
        winners((list(col) for col in zip(*scores, strict=True)), temperature, null)
    )
    links = {}
    for i, forward in enumerate(winners(scores, temperature, null)):
        if forward:
            j, s = forward
            if backward[j] and backward[j][0] == i:
                links[i, j] = s * backward[j][1]
    return links


def select(links, size, cutoff, eighths=1):
    if type(eighths) is not int or not 1 <= eighths <= 8:
        raise ValueError("Invalid minimum support")
    if not 0 <= cutoff <= 1:
        raise ValueError("Invalid threshold")
    retained = {p for p, v in links.items() if v >= cutoff}
    return retained if len(retained) >= max(3, (size * eighths + 7) // 8) else set()


def match(matrices, *, share, temperature, null, cutoff, eighths=1):
    scores = combine(matrices, share)
    links = strengths(scores, temperature, null)
    return select(links, max(len(scores), len(scores[0])), cutoff, eighths)
