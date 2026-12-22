"""Compare two local sources of labelled spans on one unchanged text.

Inputs use half-open character offsets. The lexicon is expected to produce
disjoint proposals. Keep the two original responses and their evidence.
"""

from collections import defaultdict


def _checked(text, spans):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Missing source")
    items = set()
    for start, end, label in spans:
        if not (
            type(start) is int
            and type(end) is int
            and 0 <= start < end <= len(text)
            and text[start:end].strip()
            and isinstance(label, str)
            and label.strip()
        ):
            raise ValueError("Invalid labelled span")
        items.add((start, end, label))
    return items


def _key(text, span):
    start, end, label = span
    return text[start:end], label


def supported_terms(training_rows):
    """Keep terms correct in two distinct texts and never contradicted in training.

    Check only occurrences proposed by the same lexicon as at review time.
    Rows are (source text, lexicon proposals, reference spans).
    """
    correct = defaultdict(set)
    rejected = set()
    labels = defaultdict(set)
    for text, proposals, reference in training_rows:
        truth = _checked(text, reference)
        for span in truth:
            phrase, label = _key(text, span)
            labels[phrase].add(label)
        for span in _checked(text, proposals):
            key = _key(text, span)
            if span in truth:
                correct[key].add(text)
            else:
                rejected.add(key)
    return frozenset(
        key
        for key, sources in correct.items()
        if len(sources) >= 2 and key not in rejected and len(labels[key[0]]) == 1
    )


def review(text, model, proposals, supported):
    """Group suggestions without changing the model answer or accepting a decision."""
    primary = _checked(text, model)
    lexicon = sorted(_checked(text, proposals))
    if any(lexicon[i - 1][1] > lexicon[i][0] for i in range(1, len(lexicon))):
        raise ValueError("Overlapping lexicon entries")
    groups = {k: [] for k in ("agreement", "conflict", "supported_gap", "other_gap")}
    for span in lexicon:
        start, end, _ = span
        overlaps = {s for s in primary if s[0] < end and start < s[1]}
        if overlaps == {span}:
            kind = "agreement"
        elif overlaps:
            kind = "conflict"
        elif _key(text, span) in supported:
            kind = "supported_gap"
        else:
            kind = "other_gap"
        groups[kind].append(span)
    return groups
