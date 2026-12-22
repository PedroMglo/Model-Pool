"""Choose a lookup order for a three-list reserved review, never a category."""

from collections import Counter


def support(voter, lexical):
    """Count matches for the leading category among up to eight lexical examples."""
    if not lexical:
        return 0
    label = voter.labels[lexical[0]]
    return sum(voter.labels[i] == label for i in lexical[:8])


class ReviewOrder:
    """Compare two follow-up providers on historical conflict rates and unit costs.

    Fit only on complete development rankings. The final fusion must always use
    the original provider order, regardless of the order used to request them.
    """

    def __init__(self, history):
        self.counts = Counter()
        self.conflicts = [Counter(), Counter()]
        for level, first, second in history:
            if (
                type(level) is not int
                or not 0 <= level <= 8
                or type(first) is not bool
                or type(second) is not bool
            ):
                raise ValueError("Invalid history")
            for key in (level, None):
                self.counts[key] += 1
                self.conflicts[0][key] += first
                self.conflicts[1][key] += second
        if not self.counts:
            raise ValueError("Missing complete development examples")

    def choose(self, level, costs=(1, 1)):
        """Return index 0 or 1. Use None for the global comparison."""
        if level is not None and (type(level) is not int or not 0 <= level <= 8):
            raise ValueError("Invalid support")
        if len(costs) != 2 or any(type(c) is not int or c <= 0 for c in costs):
            raise ValueError("Use positive integer costs in the same units")
        if self.counts[level] < 32:
            level = None
        # A conflict with provider A saves the price of B. The denominator
        # and the initial cost of consulting both are common to both orders.
        a = self.conflicts[0][level] * costs[1]
        b = self.conflicts[1][level] * costs[0]
        return int(b > a or (a == b and costs[1] < costs[0]))
