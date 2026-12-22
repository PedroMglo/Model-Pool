"""Use a private corpus index and one MCP encoder to suggest a source for review."""

from examples.passage_index import PassageIndex
from examples.peer_review import preferred_source


class ReviewIndex:
    def __init__(self, passages, *, expand=False):
        self.passages = tuple(passages)
        self.index = PassageIndex(self.passages, expand=expand)
        self.reverse = PassageIndex(self.passages[::-1], expand=expand)

    def candidates(self, query, *, limit=8):
        batch = self.index.search(query, limit=limit)
        # Reversing the stable tie order also exposes ties across the shortlist boundary.
        other = self.reverse.search(query, limit=1)
        leader = (
            batch[0]
            if batch and other and batch[0] == len(self.passages) - 1 - other[0]
            else None
        )
        return batch, leader


def confirm(votes, leader, *, primary):
    """The index and rank columns must both refer to the supplied candidate order."""
    if leader is not None and (type(leader) is not int or not 0 <= leader < len(votes)):
        raise ValueError("Invalid lexical leader")
    chosen = preferred_source(votes, primary, peers=[])
    return leader if chosen == leader else None
