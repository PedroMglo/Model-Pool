"""Suggest a visible page for review from OCR, speech and a private page index."""

import re

from model_pool_mcp.retrieval import lexical, ranks


def clean(text):
    # Discard page numbers and timestamps on both sides.
    return " ".join(re.findall(r"[^\W\d_]{3,}", text.casefold()))


def winner(scores):
    top = max(scores, default=0)
    return scores.index(top) + 1 if top > 0 and scores.count(top) == 1 else None


def suggest(pages, screen, speech):
    """Return one-based page numbers or None. Speech alone cannot establish visibility."""
    corpus = [clean(p) for p in pages]
    audit = {}
    visual = lexical(clean(screen), corpus, review=audit)
    spoken = lexical(clean(speech), corpus)
    combined = [0.0] * len(pages)
    for channel in (visual, spoken):
        for key, rank in ranks(channel, positive_only=True).items():
            combined[int(key)] += 1 / (60 + rank)
    image = winner(visual)
    audio = winner(spoken)
    strong = image if audit["stop"] else None
    # In a weak match require two distinct visual terms, including a rare one.
    corroborated = (
        image is not None
        and image == audio
        and audit["matched_terms"] >= 2
        and audit["rare_terms"] >= 1
    )
    return {
        "screen": image,
        "speech": audio,
        "fusion": winner(combined),
        "margin": strong,
        "selective": image if strong or corroborated else None,
    }
