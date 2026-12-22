"""Shortlist passages using context from the sources they belong to."""

from examples.field_search import FieldSearch, leaders, matches


class SourceSearch:
    def __init__(self, passages, sources):
        if not passages or len(passages) != len(sources):
            raise ValueError("Supply one source per passage")
        groups = {}
        for text, source in zip(passages, sources, strict=True):
            if (
                not isinstance(source, str)
                or not source.strip()
                or not isinstance(text, str)
                or not text.strip()
            ):
                raise ValueError("Expected text and source")
            groups.setdefault(source, []).append(text)
        order = {name: i for i, name in enumerate(groups)}
        self.source_ids = tuple(order[s] for s in sources)
        self.pages = FieldSearch(passages)
        self.documents = FieldSearch(["\n".join(items) for items in groups.values()])

    def search(self, query, *, limit=16):
        """Return passage positions. Context alone cannot introduce a passage."""
        if (
            not isinstance(query, str)
            or not query.strip()
            or type(limit) is not int
            or not 1 <= limit <= 16
        ):
            raise ValueError("Expected a query and a limit from one to sixteen")
        pages = matches(self.pages.title, query)
        docs = matches(self.documents.title, query)
        if not pages or not docs:
            return leaders(pages, limit)
        weight = max(pages.values()) / max(docs.values())
        return leaders(
            {i: v + weight * docs.get(self.source_ids[i], 0) for i, v in pages.items()},
            limit,
        )
