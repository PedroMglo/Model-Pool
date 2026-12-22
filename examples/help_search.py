"""An offline help viewer. Only the query and candidate excerpts leave the index."""

from examples.passage_index import PassageIndex


class HelpSearch:
    def __init__(self, pages):
        if not pages or not all(isinstance(k, str) and k for k in pages):
            raise ValueError("Expected page identifiers")
        self.ids = tuple(sorted(pages))
        self.pages = tuple(pages[k] for k in self.ids)
        self.index = PassageIndex(self.pages, expand=True)

    def candidates(self, query):
        # Use the stable catalogue order, never encode retrieval rank as position.
        return tuple(sorted(self.index.search(query, limit=8)))

    def request(self, query, candidates, language, policy):
        if (
            not candidates
            or len(candidates) != len(set(candidates))
            or not all(type(i) is int and 0 <= i < len(self.ids) for i in candidates)
        ):
            raise ValueError("Expected distinct local page positions")
        return {
            "language": language,
            "policy": policy,
            "capabilities": ["rerank"],
            "inputs": {
                "query": query,
                "passages": [self.pages[i] for i in candidates],
                "retrieval_mode": "cooperative",
                "retrieval_overflow": "pool",
                "retrieval_support_limit": 1,
            },
        }

    def resolve(self, candidates, response):
        if (
            response.get("status") == "abstain"
            and response.get("error", {}).get("code") == "insufficient_evidence"
        ):
            return None
        result = response.get("result") or {}
        top = result.get("tied_first", [])
        support = result.get("support", {})
        if (
            response.get("status") != "ok"
            or len(top) != 1
            or type(top[0]) is not int
            or not 0 <= top[0] < len(candidates)
            or support.get("lexical_limit") != 1
            or support.get("decision") not in {"bm25", "exact"}
        ):
            raise ValueError("No verified candidate mapping")
        index = candidates[top[0]]
        hits = result.get("ranking") or []
        if (
            not hits
            or hits[0].get("index") != top[0]
            or hits[0].get("text") != self.pages[index]
        ):
            raise ValueError("Mismatched help excerpt")
        return self.ids[index]
