"""Private multi-field BM25 search over a consumer's documents."""

import math
from collections import defaultdict

from examples.passage_index import Field, features


def matches(field, query):
    # Sparse equivalent of Field.scores. Keep only documents with a positive vote.
    parts = defaultdict(list)
    for term in dict.fromkeys(features(query, field.name)):
        for i, weight in field.postings.get(term, ()):
            parts[i].append(weight)
    return {i: math.fsum(values) for i, values in parts.items()}


def leaders(scores, limit):
    return sorted(scores, key=lambda i: (-scores[i], i))[:limit]


class FieldSearch:
    """Return candidate positions only. No documents or global index enter a model."""

    def __init__(self, titles, bodies=None, *, expand=False):
        if not titles or any(not isinstance(t, str) or not t.strip() for t in titles):
            raise ValueError("Nonempty titles required")
        if bodies is not None and (
            len(titles) != len(bodies) or any(not isinstance(t, str) for t in bodies)
        ):
            raise ValueError("Supply one body per title")
        self.title = Field(titles, "words")
        self.body = Field(bodies, "words") if bodies is not None else None
        self.extra = (
            [Field(titles, k) for k in ("pairs", "fragments")] if expand else []
        )

    def search(self, query, *, limit=8):
        if (
            not isinstance(query, str)
            or not query.strip()
            or type(limit) is not int
            or not 1 <= limit <= 16
        ):
            raise ValueError("Expected a query and a limit from one to sixteen")
        scores = matches(self.title, query)
        scale = max(scores.values(), default=1)
        for field in self.extra:
            terms = matches(field, query)
            if terms:
                peak = max(terms.values())
                for i, value in terms.items():
                    scores[i] = scores.get(i, 0) + 0.25 * scale * value / peak
        if self.body is not None:
            # Give an exact same-size score contribution to the strongest field matches.
            body = matches(self.body, query)
            if body:
                relative = max(scores.values(), default=1) / max(body.values())
                for i, value in body.items():
                    scores[i] = scores.get(i, 0) + relative * value
        return leaders(scores, limit)
