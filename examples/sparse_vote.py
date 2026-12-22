"""Conservative review suggestions for categories with few distinct examples."""

from collections import Counter

from examples.example_vote import ExampleVote


class SparseVote(ExampleVote):
    """Both providers must independently return a complete, uncontested prefix."""

    def __init__(self, examples, labels):
        super().__init__(examples, labels)
        unique = dict(zip(self.keys, self.labels, strict=True))
        self.support = Counter(v for k, v in unique.items() if k not in self.conflicts)

    def agreement(self, left, right):
        # Reuse the standard ballot's input validation before using any positions.
        for ranking in (left, right):
            self.ballot(ranking)
        if not left or not right:
            return None
        label = self.labels[left[0]]
        needed = min(8, self.support[label])
        if needed < 3:
            return None
        for ranking in (left, right):
            prefix = ranking[:needed]
            keys = {self.keys[i] for i in prefix}
            if (
                len(keys) != needed
                or self.conflicts.intersection(keys)
                or any(self.labels[i] != label for i in prefix)
            ):
                return None
        return label
