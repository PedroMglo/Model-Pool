"""Consumer-side review proposals from a private, labelled example collection."""

from collections import Counter


class ExampleVote:
    """A repeated normalized text is one example, even with multiple IDs."""

    def __init__(self, examples, labels):
        if not examples or len(examples) != len(labels):
            raise ValueError("Provide one label per example")
        if any(not isinstance(s, str) or not s.strip() for s in examples):
            raise ValueError("Expected text examples")
        if any(
            not (type(label) is int or (type(label) is str and label.strip()))
            for label in labels
        ):
            raise ValueError("Expected integer or text labels")
        self.keys = tuple(" ".join(s.casefold().split()) for s in examples)
        self.labels = tuple(labels)
        unique = {}
        self.conflicts = set()
        for key, label in zip(self.keys, self.labels, strict=True):
            if unique.setdefault(key, label) != label:
                self.conflicts.add(key)

    def ballot(self, shortlist):
        """Return majority and unanimity over exactly eight distinct examples."""
        if (
            not isinstance(shortlist, list)
            or len(shortlist) > 8
            or any(type(i) is not int or not 0 <= i < len(self.keys) for i in shortlist)
            or len(set(shortlist)) != len(shortlist)
        ):
            raise ValueError("Invalid shortlist")
        keys = {self.keys[i] for i in shortlist}
        if len(keys) != 8 or self.conflicts.intersection(keys):
            return None, None
        label, count = Counter(self.labels[i] for i in shortlist).most_common(1)[0]
        return label if count > 4 else None, label if count == 8 else None

    def cascade(self, shortlists):
        """Stop on the first unanimous list unless a previous majority disagreed.

        Supply a lazy iterable in increasing cost order. The returned count is
        how many lists were read. Consensus cannot verify a critical decision.
        """
        leaders = set()
        count = 0
        for count, shortlist in enumerate(shortlists, 1):
            majority, unanimous = self.ballot(shortlist)
            if majority is not None:
                leaders.add(majority)
            if len(leaders) > 1:
                return None, count, "conflict"
            if unanimous is not None:
                return unanimous, count, "unanimous"
        if count == 0:
            raise ValueError("Missing providers")
        return None, count, "insufficient"
