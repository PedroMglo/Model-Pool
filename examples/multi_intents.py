"""Private multi-label review. Provider ranks must share example IDs and scope."""

from collections import Counter
from itertools import combinations


def labels(values):
    if not isinstance(values, (tuple, list)) or not all(
        type(k) is str and k.strip() for k in values
    ):
        raise ValueError("Provide a sequence of nonempty label names")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate label in one annotation")
    return tuple(sorted(values))


def majority(sets):
    """Vote on each component separately. A short list cannot form a quorum."""
    if len(sets) != 3:
        return ()
    counts = Counter(k for item in sets for k in item)
    return tuple(sorted(k for k, n in counts.items() if n >= 2))


class MultiIntentReview:
    """Compare sets without inventing a winner when the evidence conflicts."""

    def __init__(self, examples, annotations):
        if not examples or len(examples) != len(annotations):
            raise ValueError("One annotation per example required")
        keys = set()
        for text in examples:
            if type(text) is not str or not text.strip():
                raise ValueError("Missing example")
            keys.add(" ".join(text.casefold().split()))
        if len(keys) != len(examples):
            raise ValueError("Resolve repeated examples before voting")
        self.support = tuple(labels(item) for item in annotations)

    def ballot(self, positions):
        if (
            not isinstance(positions, list)
            or len(positions) > 16
            or any(
                type(i) is not int or not 0 <= i < len(self.support) for i in positions
            )
            or len(set(positions)) != len(positions)
        ):
            raise ValueError("Invalid ranking")
        top = [self.support[i] for i in positions[:3]]
        return {
            "majority": majority(top),
            "unanimous": top[0] if len(top) == 3 and len(set(top)) == 1 else (),
            "nearest": top[0] if top else (),
        }

    def compare(self, singles, fused):
        """Keep individual votes, corroborations, fusion and ablations separate."""
        if len(singles) != 3 or any(
            type(k) is not str or not k.isalnum() for k in singles
        ):
            raise ValueError("Supply three named specialists")
        teams = {
            "+".join(group): group for n in (2, 3) for group in combinations(singles, n)
        }
        if set(teams) != set(fused):
            raise ValueError("Missing or unexpected team")
        ballots = {k: self.ballot(v) for k, v in (singles | fused).items()}
        out = {
            f"{k}.{method}": vote
            for k, b in ballots.items()
            for method, vote in b.items()
        }
        for name, group in teams.items():
            votes = [ballots[k]["majority"] for k in group]
            out[name + ".agreement"] = votes[0] if len(set(votes)) == 1 else ()
            if len(group) == 3:
                out[name + ".quorum"] = majority(votes)
        return out
