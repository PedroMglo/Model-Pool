"""Prepare direct claim batches without changing the order or repairing any text."""

from model_pool_mcp.contracts import Inputs, Request


def prepare_claim_batches(records, language, *, max_steps=64):
    """Return (original indices, request) groups and rejected original indices.

    The caller keeps all records. For each response map relation index j to
    indices[j]. Always report rejected indices, including when every row fails.
    Character limits can be checked locally. Model token limits still apply.
    """
    if (
        type(max_steps) is not int
        or not 1 <= max_steps <= 64
        or language not in ("pt", "en", "multilingual")
    ):
        raise ValueError("Invalid language or step budget")
    requests = []
    rejected = []
    indices = []
    pairs = []
    size = 0

    def flush():
        request = Request(
            capabilities=["verify_claim"],
            inputs=Inputs(claim_pairs=pairs),
            language=language,
            policy={"max_steps": len(pairs), "include_intermediate": True},
        )
        requests.append((tuple(indices), request.model_dump(exclude_unset=True)))

    for index, record in enumerate(records):
        try:
            pair = Inputs(claim_pairs=[record]).claim_pairs[0]
        except ValueError:
            rejected.append(index)
            continue
        length = len(pair.claim) + len(pair.evidence)
        if pairs and (len(pairs) == max_steps or size + length > 120000):
            flush()
            indices = []
            pairs = []
            size = 0
        pairs.append(pair)
        indices.append(index)
        size += length
    if pairs:
        flush()
    return requests, rejected
