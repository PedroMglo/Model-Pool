"""Identify potentially repeated detections while retaining every input position."""

import math


def _overlap(a, b):
    x, y, w, h = a
    u, v, p, q = b
    width = max(0, min(x + w / 2, u + p / 2) - max(x - w / 2, u - p / 2))
    height = max(0, min(y + h / 2, v + q / 2) - max(y - h / 2, v - q / 2))
    common = width * height
    union = w * h + p * q - common
    return common / union if union > 0 else 0.0


def review(objects):
    """Use normalized cxcywh. A flagged position may still be a distinct object."""
    if not isinstance(objects, list) or not 1 <= len(objects) <= 100:
        raise ValueError("Expected one detector response")
    for item in objects:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("label"), str)
            or not item["label"].strip()
        ):
            raise ValueError("Expected a labelled detection")
        box = item.get("cxcywh")
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(
                type(x) in (float, int) and 0 <= x <= 1 and math.isfinite(x)
                for x in [*box, item.get("score")]
            )
            or min(box[2:]) <= 0
        ):
            raise ValueError("Invalid detection coordinates or confidence")
    kept = []
    flagged = []
    for i in sorted(range(len(objects)), key=lambda j: -objects[j]["score"]):
        current = objects[i]
        for j in kept:
            if current["label"] != objects[j]["label"]:
                continue
            overlap = _overlap(current["cxcywh"], objects[j]["cxcywh"])
            if overlap >= 0.5:
                flagged.append({"position": i, "overlaps": j, "iou": overlap})
                break
        else:
            kept.append(i)
    return {"kept": kept, "review": flagged}
