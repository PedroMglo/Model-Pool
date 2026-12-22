"""Queue a possible translation for review only if three rankings agree."""

import math


def suggest(ballots, rerank):
    """The callback returns (original candidate index, gap to second place).

    Supply two independent rank lists in unchanged candidate order. Mean ranks
    denote ties. When they disagree, the third model cannot change the verdict.
    """
    if len(ballots) != 2:
        raise ValueError("Expected two independent encoders")
    left, right = ballots
    if len(left) != len(right) or len(left) < 2:
        raise ValueError("Candidates must match")
    for ranks in ballots:
        if not all(
            type(v) in (float, int) and math.isfinite(v) and 1 <= v <= len(ranks)
            for v in ranks
        ):
            raise ValueError("Invalid rank")
        if any(
            value != 1 + sum(r < value for r in ranks) + (ranks.count(value) - 1) / 2
            for value in ranks
        ):
            raise ValueError("Invalid tie positions")
    if 1 not in left or 1 not in right or left.index(1) != right.index(1):
        return None
    winner, gap = rerank()
    if type(gap) not in (int, float) or not math.isfinite(gap) or gap < 0:
        raise ValueError("Invalid lead")
    if gap <= 1e-12:
        return None
    if type(winner) is not int or not 0 <= winner < len(left):
        raise ValueError("Invalid original index")
    return winner if winner == left.index(1) else None
