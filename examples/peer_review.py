"""Use peers to corroborate a preferred retriever for reading suggestions."""

from examples.passage_review import shortlist


def preferred_source(votes, preferred, *, peers):
    """Return a zero-based passage or None. A peer may veto but cannot replace it."""
    peers = tuple(peers)
    if not preferred or preferred in peers or len(set(peers)) != len(peers):
        raise ValueError("Invalid roles")
    first = [i for i, row in enumerate(votes) if row.get(preferred) == 1]
    if len(first) != 1:
        return None
    pool = {preferred, *peers}
    filtered = [{k: v for k, v in row.items() if k in pool} for row in votes]
    return shortlist(first, filtered, rule="supported" if peers else "unique")
