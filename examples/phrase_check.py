"""Conservative transcript suggestions for a reviewer. No language model required."""

import re
import unicodedata

from examples.transcript_review import evidence


def tokens(text):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


def phrases(words):
    return {tuple(words[i : i + 4]) for i in range(len(words) - 3)}


def distance(a, b):
    """Minimum single-word edits, using a row of memory."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, word in enumerate(a, 1):
        row = [i]
        for j, other in enumerate(b, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + int(word != other)))
        prev = row
    return prev[-1]


def phrase_check(left, right):
    """Narrow unique, reciprocal word-overlap matches to near transcripts."""
    if any(len(s) > 4096 for col in (left, right) for s in col):
        raise ValueError("Excerpt too long")
    mutual, _, strong = evidence(left, right)
    links = set()
    for i, j in mutual & strong:
        a, b = tokens(left[i]), tokens(right[j])
        if phrases(a) & phrases(b) and 5 * distance(a, b) <= 2 * max(len(a), len(b)):
            links.add((i, j))
    return links
