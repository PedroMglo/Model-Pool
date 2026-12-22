"""Bound human review work without accepting or modifying any model results."""

from examples.entity_review import review


def suggestions(requests, *, limit, priority="supported"):
    """Return original row numbers and half-open spans, never the source texts.

    Each item is (text, model_spans, dictionary_spans, supported_terms).
    Choose 'source' for plain reading order and 'spread' for at most one
    suggestion per source row before considering a second one.
    """
    if type(limit) is not int or limit < 0:
        raise ValueError("Invalid suggestion limit")
    if priority not in ("supported", "source", "spread"):
        raise ValueError("Unknown review priority")
    if not limit:
        return []
    pending = []
    for row, inputs in enumerate(requests):
        groups = review(*inputs)
        candidates = [
            (kind == "other_gap", span)
            for kind in ("supported_gap", "other_gap")
            for span in groups[kind]
        ]
        if priority == "source":
            candidates.sort(key=lambda pair: pair[1])
        for rank, (other, span) in enumerate(candidates):
            key = (
                rank if priority == "spread" else 0,
                other if priority != "source" else False,
                row,
                span,
            )
            pending.append((key, row, span, not other))
    return [
        {"row": row, "span": span, "supported": support}
        for _, row, span, support in sorted(pending)[:limit]
    ]
