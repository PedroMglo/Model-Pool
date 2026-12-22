"""One isolated model load, with independent context and offsets for every text."""

from .errors import PoolError


def extract(model, data, limit):
    grouped = not data["text"]
    groups = (
        (data.get("entity_batches") or [data["texts"]]) if grouped else [[data["text"]]]
    )
    for group in groups:
        for text in group:
            if len(list(model.data_processor.words_splitter(text))) > limit:
                raise PoolError("token_limit", "Split entity inputs into shorter spans")
    entities, empty = [], []
    index = 0
    for group in groups:
        for text in group:
            found = model.predict_entities(text, data["labels"], threshold=0.5)
            if not found:
                empty.append(index)
            entities.extend(
                {**item, "text_index": index} if grouped else item for item in found
            )
            index += 1
    result = {
        "entities": entities,
        "limitations": [
            "Uncalibrated entity scores; benchmark multilingual precision and recall."
        ],
    }
    if grouped:
        result.update(
            text_count=index, batch_sizes=list(map(len, groups)), without_hits=empty
        )
    return result
