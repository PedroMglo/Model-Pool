"""Conservative, opt-in speech quality check without further inference."""

import re


def has_speech(segments):
    """A transcript needs lexical content. Preserve punctuation around real words."""
    return any(c.isalnum() for segment in segments for c in segment["text"])


def rapid_repetition(segments):
    """Check individual segments and adjacent pairs for dense word loops.

    Require at least 32 tokens, four complete copies and more than eight
    tokens per second. A match is a reason to abstain, never to edit text.
    """
    prior = []
    previous = None
    for segment in segments:
        words = re.findall(r"\w+", segment["text"].casefold())
        start, end = segment["start"], segment["end"]
        if _loop(words, end - start):
            return True
        if previous is not None and prior and words:
            span = max(end, previous["end"]) - min(start, previous["start"])
            if _loop(prior + words, span):
                return True
        previous, prior = segment, words
    return False


def _loop(words, seconds):
    if len(words) < 32 or len(words) <= 8 * seconds:
        return False
    for period in range(1, min(12, len(words) // 4) + 1):
        # Count consecutive matches against the same sequence shifted by
        # one period. The initial period itself contributes to the span.
        matches = 0
        for i in range(period, len(words)):
            matches = matches + 1 if words[i] == words[i - period] else 0
            if matches + period >= max(32, 4 * period):
                return True
    return False
