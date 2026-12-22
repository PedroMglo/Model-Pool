"""Order paired suggestions for inspection. Hidden translation keys are never inputs."""

from examples.balanced_pairs import allocate, decide, similarity


def queues(spaces, *, first_weight, null, temperature, balanced, threshold, support):
    """Compare review orders on the same proposed links, in descending review priority."""
    if len(spaces) != 2:
        raise ValueError("Provide two independent passage spaces")

    def weights(selected, share):
        return allocate(
            similarity(selected, first_weight=share),
            null=null,
            temperature=temperature,
            balanced=balanced,
        )

    primary = weights(spaces, first_weight)
    links = decide(primary, threshold=threshold, support=support)
    a, b = (weights([space], 1) for space in spaces)
    rankings = {
        "proposal": primary,
        "first": a,
        "second": b,
        "weakest": (a + b - abs(a - b)) / 2,
        "disagreement": -abs(a - b),
    }
    # Source and target positions break exact ties only.
    return {
        name: sorted(links, key=lambda pair: (matrix[pair], pair))
        for name, matrix in rankings.items()
    }
