"""Identify potentially missing components for a human reviewer."""

from collections import Counter, defaultdict

from examples.multi_intents import MultiIntentReview, labels
from examples.passage_index import features


def phrases(text):
    if type(text) is not str or not text.strip():
        raise ValueError("Nonempty text required")
    words = features(text, "words")
    return {
        tuple(words[i : i + length])
        for length in (1, 2, 3)
        for i in range(len(words) - length + 1)
    }


class IntentCues:
    """Private word and phrase evidence from the consumer's support only."""

    def __init__(self, examples, annotations):
        self.voter = MultiIntentReview(examples, annotations)
        self.rates = Counter()
        self.matches = defaultdict(list)
        self.counts = defaultdict(Counter)
        for i, (text, tags) in enumerate(
            zip(examples, self.voter.support, strict=True)
        ):
            self.rates.update(tags)
            for key in phrases(text):
                self.matches[key].append(i)
                self.counts[key].update(tags)

    def evidence(self, text):
        """One record per supported component, with private support positions."""
        records = {}
        n = len(self.voter.support)
        for key in sorted(phrases(text)):
            hits = self.matches.get(key, ())
            if len(hits) < 3:
                continue
            for tag, count in self.counts[key].items():
                if 5 * count < 4 * len(hits) or count * n < 2 * self.rates[tag] * len(
                    hits
                ):
                    continue
                rank = (count / len(hits), count, len(key))
                if tag not in records or rank > records[tag][0]:
                    records[tag] = (
                        rank,
                        {"phrase": key, "positive": count, "positions": tuple(hits)},
                    )
        return {tag: row for tag, (_, row) in records.items()}

    def additions(self, text, proposal, rankings):
        """Only flag extras if each of two or more providers supplies an example."""
        baseline = labels(proposal)
        if not isinstance(rankings, dict) or len(rankings) < 2:
            raise ValueError("Supply rankings from at least two providers")
        providers = defaultdict(list)
        for name, positions in rankings.items():
            self.voter.ballot(positions)
            seen = {tag for i in positions for tag in self.voter.support[i]}
            for tag in seen:
                providers[tag].append(name)
        if not baseline:
            return {}
        return {
            tag: {**record, "providers": sorted(providers[tag])}
            for tag, record in self.evidence(text).items()
            if tag not in baseline and len(providers[tag]) >= 2
        }
