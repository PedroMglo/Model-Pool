"""A bounded projection of Docling's structured output."""

import math

from .errors import PoolError

MAX_BLOCKS = 2000
MAX_CELLS = 10000
MAX_TEXT = 300000


def location(box):
    if box is None:
        return None
    values = [box.l, box.t, box.r, box.b]
    if not all(math.isfinite(value) for value in values):
        raise PoolError("invalid_output", "Invalid layout coordinates")
    return {"bbox": values, "origin": box.coord_origin.value, "unit": "point"}


def project(document, first, last, total_pages):
    pages = []
    for number, page in sorted(document.pages.items()):
        if not first <= number <= last:
            raise PoolError("invalid_output", "Layout page outside requested range")
        pages.append(
            {"page": number, "width": page.size.width, "height": page.size.height}
        )

    blocks = []
    seen_pages = set()
    chars = cells = 0
    for node, depth in document.iterate_items(with_groups=True):
        if len(blocks) >= MAX_BLOCKS:
            raise PoolError(
                "output_limit", "Too many layout blocks. Select fewer pages"
            )
        refs = []
        for prov in getattr(node, "prov", ()):
            if not first <= prov.page_no <= last:
                raise PoolError("invalid_output", "Block references an unexpected page")
            refs.append({"page": prov.page_no, "location": location(prov.bbox)})
        parent = node.parent.cref if node.parent else None
        block = {
            "id": node.self_ref,
            "parent_id": parent,
            "depth": depth,
            "kind": node.label.value,
            "references": refs,
        }
        value = getattr(node, "text", None)
        if value is not None:
            block["text"] = value
            chars += len(value)
            if value.strip():
                seen_pages.update(ref["page"] for ref in refs)
        level = getattr(node, "level", None)
        if level is not None:
            block["heading_level"] = level
        table = getattr(getattr(node, "data", None), "table_cells", None)
        if table is not None:
            cells += len(table)
            if cells > MAX_CELLS:
                raise PoolError(
                    "output_limit", "Too many table cells. Select fewer pages"
                )
            block["table"] = {
                "rows": node.data.num_rows,
                "columns": node.data.num_cols,
                "cells": [
                    {
                        "row": [cell.start_row_offset_idx, cell.end_row_offset_idx],
                        "column": [cell.start_col_offset_idx, cell.end_col_offset_idx],
                        "text": cell.text,
                        "column_header": cell.column_header,
                        "row_header": cell.row_header,
                        "location": location(cell.bbox),
                    }
                    for cell in table
                ],
            }
            chars += sum(len(cell.text) for cell in table)
            if any(cell.text.strip() for cell in table):
                seen_pages.update(ref["page"] for ref in refs)
        if chars > MAX_TEXT:
            raise PoolError(
                "output_limit", "Layout text exceeds limit. Select fewer pages"
            )
        blocks.append(block)
    if not seen_pages:
        raise PoolError(
            "empty_document", "No readable page content in structured layout"
        )
    return {
        "schema_version": 1,
        "range": [first, last],
        "total_pages": total_pages,
        "pages": pages,
        "blocks": blocks,
        "pages_without_text": sorted(set(range(first, last + 1)) - seen_pages),
        "next_page": last + 1 if last < total_pages else None,
        "limitations": [
            "Block IDs are local to this conversion. Geometry and hierarchy are inferred.",
            "Cell geometry uses the table block's page reference when it has a single page.",
        ],
    }
