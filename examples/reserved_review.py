"""Consumer-side cancellation for a full, unanimous eight-example review ballot."""

from examples.example_vote import ExampleVote


class ReservedReview(ExampleVote):
    """Three fixed providers, two guaranteed leaders each. Keep labels private."""

    def inputs(self, rankings, scope):
        if not 1 <= len(rankings) <= 3:
            raise ValueError("Expected one to three rankings")
        lists = []
        groups = {}
        ids = []
        for positions in rankings:
            if (
                not isinstance(positions, list)
                or len(positions) > 16
                or any(
                    type(i) is not int or not 0 <= i < len(self.keys) for i in positions
                )
                or len(set(positions)) != len(positions)
            ):
                raise ValueError("Invalid positions")
            prefix = positions[:2] if len(rankings) < 3 else positions[:]
            lists.append({"positions": prefix, "scope": scope})
            if len(rankings) < 3:
                ids.extend(
                    groups.setdefault(self.labels[i], len(groups)) for i in prefix
                )
        spec = {"size": len(self.keys), "limit": 8, "reserve": True, "lists": lists}
        if len(rankings) < 3:
            spec.update(total_lists=3, protected_groups=ids)
        return {"retrieval_mode": "rank_fusion", "rank_fusion": spec}

    def should_stop(self, response, rankings, scope):
        """Refuse inconsistent certificates. A continuation is never a proposal."""
        result = response.get("result") or {}
        protected = {i for r in rankings for i in r[:2]}
        reason = None
        if len(self.keys) < 8:
            reason = "small_corpus"
        elif len({self.labels[i] for i in protected}) > 1:
            reason = "protected_conflict"
        if not (
            1 <= len(rankings) < 3
            and response.get("status") == "ok"
            and result.get("method") == "reserved_unanimity"
            and result.get("scope") == scope
            and result.get("source") == "consumer"
            and result.get("quota") == 2
            and result.get("limit") == 8
            and result.get("protected_count") == len(protected)
            and result.get("remaining") == 3 - len(rankings)
            and result.get("skip_remaining") is (reason is not None)
            and "reason" in result
            and result["reason"] == reason
            and "ranking" not in result
        ):
            raise ValueError("Missing or inconsistent check")
        return result["skip_remaining"]
