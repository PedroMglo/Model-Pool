"""Check whether a private example catalogue can support a review policy."""

from collections import Counter

from examples.sparse_vote import SparseVote


class SupportVote(SparseVote):
    """Use one fixed threshold for every category, never lower it at runtime."""

    def __init__(self, examples, labels, *, required=8):
        if type(required) is not int or required not in (3, 8):
            raise ValueError("Choose eight examples or the experimental three")
        super().__init__(examples, labels)
        self.required = required
        self.eligible = frozenset(
            label for label, n in self.support.items() if n >= required
        )

    def ballot(self, shortlist):
        baseline = super().ballot(shortlist)
        if self.required == 8:
            return baseline
        top = shortlist[: self.required]
        keys = {self.keys[i] for i in top}
        if len(keys) != self.required or self.conflicts.intersection(keys):
            return None, None
        label, count = Counter(self.labels[i] for i in top).most_common(1)[0]
        return (
            label if count * 2 > self.required else None,
            label if count == self.required else None,
        )

    def cascade(self, shortlists):
        """Return before requesting any ranks if unanimity is unattainable."""
        if not self.eligible:
            return None, 0, "insufficient_support"
        return super().cascade(shortlists)
