"""Adapt grouped embed results for an index accepting one batch of up to 16."""


def unpack_batches(result):
    """Preserve representation, role, ordering and complete group boundaries."""
    if not isinstance(result, dict):
        raise TypeError("Expected a grouped embedding result")
    sizes = result.get("batch_sizes")
    vectors = result.get("vectors")
    if (
        not isinstance(sizes, list)
        or not 1 <= len(sizes) <= 4
        or any(type(size) is not int or not 1 <= size <= 16 for size in sizes)
        or not isinstance(vectors, list)
        or sum(sizes) != len(vectors)
    ):
        raise ValueError("Invalid group boundaries")
    header = {
        key: value
        for key, value in result.items()
        if key not in ("batch_sizes", "vectors")
    }
    batches = []
    start = 0
    for size in sizes:
        batches.append({**header, "vectors": vectors[start : start + size]})
        start += size
    return batches
