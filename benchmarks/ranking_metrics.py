"""Shared graded retrieval metrics for labeled benchmark candidates."""

import math


def rank_metrics(hits, gold, k):
    gains = [gold.get(key, 0) for key in hits[:k]]
    reciprocal = next((1 / i for i, gain in enumerate(gains, 1) if gain), 0)
    ideal = sorted(gold.values(), reverse=True)[:k]

    def dcg(values):
        return sum((2**gain - 1) / math.log2(i + 2) for i, gain in enumerate(values))

    positives = sum(bool(gain) for gain in gains)
    return {
        "precision": positives / k,
        "recall": positives / len(gold) if gold else None,
        "mrr": reciprocal if gold else None,
        "ndcg": dcg(gains) / dcg(ideal) if ideal else None,
    }
