"""Request-local BM25 postings for repeated searches over the same passages."""

import math
import re
from collections import Counter


def terms(text):
    return re.findall(r"[^\W_]+", text.casefold())


class LexicalIndex:
    """Optional query vocabulary restricts storage, never document length or IDF."""

    def __init__(self, passages, vocabulary=None, check=None):
        from array import array

        import numpy as np

        lengths = []
        postings = {}
        for i, text in enumerate(passages):
            if check and i % 256 == 0:
                check()
            tokens = terms(text)
            lengths.append(len(tokens))
            counts = Counter(tokens)
            for term, freq in counts.items():
                if vocabulary is not None and term not in vocabulary:
                    continue
                if term not in postings:
                    postings[term] = array("I")
                postings[term].extend((i, freq))
        if not lengths:
            raise ValueError("Empty corpus")
        self.size = len(lengths)
        average = sum(lengths) / self.size or 1
        factor = 1.2 * (0.25 + 0.75 * np.asarray(lengths) / average)
        self.index = {}
        for i, (term, pairs) in enumerate(postings.items()):
            if check and i % 256 == 0:
                check()
            packed = np.frombuffer(pairs, dtype=np.uintc)
            ids = packed[::2].copy()
            freq = packed[1::2]
            weight = math.log((self.size + 1) / (len(ids) + 0.5))
            self.index[term] = ids, weight * freq * 2.2 / (freq + factor[ids])

    def scores(self, query, check=None):
        import numpy as np

        values = np.zeros(self.size)
        for i, term in enumerate(sorted(set(terms(query)))):
            if check and i % 32 == 0:
                check()
            if term in self.index:
                ids, weights = self.index[term]
                values[ids] += weights
        return values

    @staticmethod
    def top(scores, limit):
        """Stable input-order tiebreak, including ties at the cutoff."""
        import numpy as np

        if limit < 1:
            raise ValueError("Invalid limit")
        n = min(len(scores), limit)
        if not n:
            return []
        cutoff = np.partition(scores, len(scores) - n)[len(scores) - n]
        high = np.flatnonzero(scores > cutoff).tolist()
        high.sort(key=lambda i: -scores[i])
        return high + np.flatnonzero(scores == cutoff)[: n - len(high)].tolist()
