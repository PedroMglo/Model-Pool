"""Conservative opt-in segmentation of a single regular native PDF table."""

import math
from statistics import median

from .errors import PoolError

MAX_COLUMNS = 32
MAX_CELLS = 10_000


def _abstain(reason):
    return {"grid_status": "abstained", "grid_reason": reason, "table": None}


def project_grid(lines, rows):
    """Keep the original row order and offsets, never fill a missing cell."""
    if len(lines) < 3:
        return _abstain("too_few_rows")
    anchors = []
    cells = []
    for index, (line, row) in enumerate(zip(lines, rows, strict=True)):
        height = median(top - y for _, y, _, top, _ in line)
        groups = []
        right = None
        for word in line:
            if right is None or word[0] - right >= height:
                groups.append([])
            elif word[0] < right - 0.1 * height:
                return _abstain("overlapping_words")
            groups[-1].append(word)
            right = word[2]
        if not anchors:
            anchors = [group[0][0] for group in groups]
            if not 2 <= len(anchors) <= MAX_COLUMNS:
                return _abstain("uncertain_column_count")
            if len(lines) * len(anchors) > MAX_CELLS:
                raise PoolError("output_limit", "Too many native table cells")
        if len(groups) != len(anchors):
            return _abstain("irregular_rows")
        start = row["start"]
        for j, group in enumerate(groups):
            left, bottom, right_edge, top, values = zip(*group, strict=True)
            if abs(min(left) - anchors[j]) > 0.35 * height:
                return _abstain("inconsistent_alignment")
            text = " ".join(values)
            end = start + len(text)
            cells.append(
                {
                    "row": [index, index + 1],
                    "column": [j, j + 1],
                    "text": text,
                    "start": start,
                    "end": end,
                    "location": {
                        "bbox": [min(left), max(top), max(right_edge), min(bottom)],
                        "origin": "BOTTOMLEFT",
                        "unit": "point",
                    },
                }
            )
            start = end + 1
    return {
        "grid_status": "inferred",
        "table": {"rows": len(rows), "columns": len(anchors), "cells": cells},
    }


def validate_grid(result):
    """Validate the entire dense reconstruction against the returned row text."""
    table = result["table"]
    if table is None:
        if result["grid_status"] != "abstained" or result.get("grid_reason") not in {
            "too_few_rows",
            "overlapping_words",
            "uncertain_column_count",
            "irregular_rows",
            "inconsistent_alignment",
        }:
            raise PoolError("invalid_output", "Invalid grid abstention")
        return
    count, width = table["rows"], table["columns"]
    if not (
        result["grid_status"] == "inferred"
        and type(count) is type(width) is int
        and count == len(result["rows"]) >= 3
        and 2 <= width <= MAX_COLUMNS
        and len(table["cells"]) == count * width <= MAX_CELLS
    ):
        raise PoolError("invalid_output", "Invalid grid shape")
    cursor = 0
    for pos, cell in enumerate(table["cells"]):
        i, j = divmod(pos, width)
        row = result["rows"][i]
        x, y, r, t = row["box"]
        location = cell["location"]
        left, top, right, bottom = location["bbox"]
        start, end = cell["start"], cell["end"]
        if not (
            cell["row"] == [i, i + 1]
            and cell["column"] == [j, j + 1]
            and location["origin"] == "BOTTOMLEFT"
            and location["unit"] == "point"
            and all(
                type(n) in (float, int) and math.isfinite(n) for n in location["bbox"]
            )
            and x <= left < right <= r
            and y <= bottom < top <= t
            and type(start) is type(end) is int
            and start == cursor < end <= row["end"]
            and cell["text"].strip()
            and result["text"][start:end] == cell["text"]
            and (j != width - 1 or end == row["end"])
            and (j == width - 1 or result["text"][end] == " ")
        ):
            raise PoolError("invalid_output", "Invalid grid coordinates")
        cursor = end + 1
