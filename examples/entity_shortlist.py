"""Shortlist textual entity additions for review. Never change the model output."""

from examples.entity_review import review


def shortlist(requests, *, limit, require_support=True):
    """Keep offsets into the original text. Symbol-only entities are out of scope.

    Each input is (text, model_spans, dictionary_spans, supported_terms).
    The default leaves unused review capacity when support runs out.
    """
    if type(limit) is not int or limit < 0 or type(require_support) is not bool:
        raise ValueError("Invalid review policy")
    if not limit:
        return []
    selected = []
    reserves = []
    for row, inputs in enumerate(requests):
        groups = review(*inputs)
        for kind, bucket in (("supported_gap", selected), ("other_gap", reserves)):
            if bucket is reserves and require_support:
                continue
            for span in groups[kind]:
                if len(bucket) >= limit:
                    break
                start, end, _ = span
                if any(c.isalnum() for c in inputs[0][start:end]):
                    bucket.append(
                        {"row": row, "span": span, "supported": kind == "supported_gap"}
                    )
    return selected + reserves[: limit - len(selected)]
