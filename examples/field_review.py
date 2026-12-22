"""Queue one candidate for review when two OCR passes agree on its value.

Both passes use the same engine. Agreement does not verify the value.
The caller supplies an async read(language) bound to one immutable image,
one field request and a shared timeout. Transport errors propagate.
"""


def single_value(answer):
    if answer.get("status") != "ok":
        return None
    result = answer.get("result") or {}
    fields = result.get("fields")
    if (
        result.get("truncated") is not False
        or not isinstance(fields, list)
        or len(fields) != 1
    ):
        return None
    record = fields[0]
    if (
        not isinstance(record, dict)
        or not record.get("field")
        or not (answer.get("result_evidence") or {}).get("fields")
    ):
        return None
    value = record.get("value")
    return value if isinstance(value, str) and value.strip() else None


async def review(read, primary, second):
    if primary == second:
        raise ValueError("Choose distinct OCR languages")
    first = single_value(await read(primary))
    other = single_value(await read(second))
    if first is None or other is None:
        return {"candidate": None, "reason": "incomplete"}
    if first != other:
        return {"candidate": None, "reason": "disagreement"}
    return {"candidate": first, "reason": "review"}
