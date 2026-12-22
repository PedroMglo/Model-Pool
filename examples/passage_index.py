"""Small in-memory index for a consumer preparing a rerank request.

Keep the corpus private to one consumer and use a stable document order.
Only positive matches are suggested. No model or corpus-specific vocabulary.
"""

import math
import re
from collections import Counter, defaultdict


def features(text, field):
    tokens = re.findall(r"[^\W_]+", text.casefold())
    if field == "words":
        return tokens
    if field == "pairs":
        return [(tokens[i - 1], tokens[i]) for i in range(1, len(tokens))]
    if field == "fragments":
        return [w[i : i + 4] for w in tokens for i in range(len(w) - 3)]
    raise ValueError("Unknown field")


class Field:
    def __init__(self, passages, name):
        self.name = name
        self.n = len(passages)
        postings = defaultdict(list)
        lengths = []
        for i, text in enumerate(passages):
            counts = Counter(features(text, name))
            lengths.append(counts.total())
            for term, count in counts.items():
                postings[term].append((i, count))
        avg = sum(lengths) / self.n or 1
        self.postings = {}
        for term, hits in postings.items():
            weight = math.log((self.n + 1) / (len(hits) + 0.5))
            self.postings[term] = [
                (
                    i,
                    weight
                    * count
                    * 2.2
                    / (count + 1.2 * (0.25 + 0.75 * lengths[i] / avg)),
                )
                for i, count in hits
            ]

    def scores(self, query):
        parts = defaultdict(list)
        for t in dict.fromkeys(features(query, self.name)):
            for i, weight in self.postings.get(t, ()):
                parts[i].append(weight)
        return [math.fsum(parts.get(i, ())) for i in range(self.n)]


class PassageIndex:
    def __init__(self, passages, *, expand=False):
        if (
            not isinstance(passages, (list, tuple))
            or not passages
            or not all(isinstance(p, str) and p.strip() for p in passages)
        ):
            raise ValueError("Expected nonempty passages")
        self.words = Field(passages, "words")
        self.extra = (
            [Field(passages, k) for k in ("pairs", "fragments")] if expand else []
        )

    def search(self, query, *, limit=8):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Empty query")
        if type(limit) is not int or not 1 <= limit <= 16:
            raise ValueError("Supply one to sixteen candidates")
        scores = self.words.scores(query)
        scale = max(scores) or 1
        for field in self.extra:
            values = field.scores(query)
            maximum = max(values)
            if maximum:
                for i, value in enumerate(values):
                    scores[i] += 0.25 * scale * value / maximum
        ranked = sorted(
            (i for i, v in enumerate(scores) if v > 0), key=lambda i: -scores[i]
        )
        return ranked[:limit]
