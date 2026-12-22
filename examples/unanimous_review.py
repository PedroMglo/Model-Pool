"""Consumer-side adapter for a unanimous eight-example review policy."""

from examples.example_vote import ExampleVote


class UnanimousReview(ExampleVote):
    """Use only with two unreserved equal-weight reciprocal-rank lists."""

    def check_inputs(self, positions, scope):
        if (
            not isinstance(positions, list)
            or len(positions) > 16
            or any(type(i) is not int or not 0 <= i < len(self.keys) for i in positions)
            or len(set(positions)) != len(positions)
        ):
            raise ValueError("Invalid positions")
        ids = {}
        # A local group represents the same label everywhere in this query.
        # Repeated or contested examples can only reduce the valid ballot size.
        groups = [ids.setdefault(self.labels[i], len(ids)) for i in positions]
        return {
            "retrieval_mode": "rank_fusion",
            "rank_fusion": {
                "size": len(self.keys),
                "limit": 8,
                "reserve": False,
                "lists": [{"positions": positions.copy(), "scope": scope}],
                "unanimity_groups": groups,
            },
        }

    def should_stop(self, response, scope):
        """Stop with no proposal. Any malformed reply aborts the request."""
        if response.get("status") != "ok":
            raise ValueError("Check unavailable")
        result = response["result"]
        bound = result["prefix_upper_bound"]
        if not (
            result.get("method") == "unanimity_bound"
            and result.get("source") == "consumer"
            and result.get("scope") == scope
            and result.get("limit") == 8
            and type(bound) is int
            and 1 <= bound <= min(len(self.keys), 8)
            and result.get("skip_second") is (bound < 8)
            and "ranking" not in result
        ):
            raise ValueError("Inconsistent check")
        return bound < 8
