"""Bounded read-only XLSX projection. Only the worker imports optional parsers."""

import math
from datetime import date, time, timedelta
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .errors import PoolError

MAX_CELLS = 2048
MAX_CHARS = 100_000
MAX_ROW = 1_048_576
MAX_COLUMN = 16_384
MAX_MEMBERS = 2048
MAX_INFLATED = 64 * 1024**2
TYPES = {"number", "boolean", "date", "duration", "formula", "error", "text"}


def _preflight(path):
    # No extraction, resolution of external links or execution of macros.
    with ZipFile(path) as archive:
        members = archive.infolist()
        if (
            len(members) > MAX_MEMBERS
            or sum(m.file_size for m in members) > MAX_INFLATED
        ):
            raise PoolError(
                "input_limit", "Worksheet archive exceeds the expanded size limit"
            )
        if len({m.filename for m in members}) != len(members) or any(
            m.flag_bits & 1
            or m.filename.startswith("/")
            or ".." in m.filename.split("/")
            or "\\" in m.filename
            or m.filename.lower().endswith("vbaproject.bin")
            for m in members
        ):
            raise PoolError("invalid_input", "Unsupported worksheet archive")


def _value(cell):
    value = cell.value
    if cell.data_type in ("f", "e"):
        if not isinstance(value, str):
            # Array and data-table formulas carry extra reference semantics.
            raise PoolError("unsupported_combination", "Unsupported compound formula")
        return ("formula" if cell.data_type == "f" else "error"), value
    if isinstance(value, (date, time)):
        return "date", value.isoformat()
    if isinstance(value, timedelta):
        return "duration", str(value.total_seconds())
    if isinstance(value, bool):
        return "boolean", "true" if value else "false"
    if isinstance(value, (float, int)) and math.isfinite(value):
        return "number", str(value)
    if isinstance(value, str):
        return "text", value
    raise PoolError("invalid_input", "Unsupported cell value")


def _window(book, sheet, first_row, row_count):
    sheets = book.worksheets
    if not 1 <= sheet <= len(sheets) <= 1024:
        raise PoolError("invalid_input", "Worksheet index out of bounds")
    page = sheets[sheet - 1]
    # Writers may omit dimension tags or report only A1 for a populated sheet.
    page.reset_dimensions()
    last, characters, cells = first_row - 1, 0, []
    more = False
    for index, row in enumerate(page.iter_rows(min_row=first_row), start=first_row):
        if index > MAX_ROW or len(row) > MAX_COLUMN:
            raise PoolError("input_limit", "Row or column exceeds the XLSX limits")
        if index >= first_row + row_count:
            more = True
            break
        pending, size = [], 0
        for cell in row:
            if cell.value is None:
                continue
            if cell.row != index:
                raise PoolError("invalid_input", "Unordered worksheet rows")
            kind, value = _value(cell)
            size += len(value)
            if characters + size > MAX_CHARS or len(cells) + len(pending) >= MAX_CELLS:
                if index == first_row:
                    raise PoolError(
                        "input_limit", "A single row exceeds the result budget"
                    )
                more = True
                break
            pending.append(
                {
                    "row": index,
                    "column": cell.column,
                    "coordinate": cell.coordinate,
                    "type": kind,
                    "value": value,
                }
            )
        if more:
            break
        last = index
        cells.extend(pending)
        characters += size
    cursor = None
    if more or sheet < len(sheets):
        cursor = {
            "sheet": sheet if more else sheet + 1,
            "first_row": last + 1 if more else 1,
            "row_count": row_count,
        }
    return {
        "sheet": {"index": sheet, "title": page.title, "visibility": page.sheet_state},
        "sheet_count": len(sheets),
        "rows": [first_row, last] if last >= first_row else None,
        "cells": cells,
        "characters": characters,
        "next_window": cursor,
        "limitations": [
            "Sparse non-empty worksheet cells. Follow next_window until null for coverage.",
            "Formula expressions are inert source text. No calculation, link lookup, chart or image interpretation.",
            "Values use reader types, not display formatting. Durations use seconds.",
        ],
    }


def read_sheet(data):
    from openpyxl import load_workbook
    from openpyxl.xml import DEFUSEDXML

    from .extended import _file

    if not DEFUSEDXML:
        raise PoolError("missing_runtime", "A protected XML reader is required")
    with TemporaryDirectory() as folder:
        path = _file(data, folder, {"xlsx"})
        try:
            _preflight(path)
            book = load_workbook(
                path, read_only=True, data_only=False, keep_links=False
            )
            try:
                return _window(
                    book,
                    **(
                        data.get("sheet_window")
                        or {"sheet": 1, "first_row": 1, "row_count": 100}
                    ),
                )
            finally:
                book.close()
        except PoolError:
            raise
        except Exception:  # noqa: BLE001 - shield reader-specific errors
            # Parser errors can include the cell contents.
            raise PoolError("invalid_input", "Unreadable XLSX workbook") from None


def _coordinate(row, column):
    letters = ""
    while column:
        column, digit = divmod(column - 1, 26)
        letters = chr(65 + digit) + letters
    return letters + str(row)


def validate_sheet(result, window):
    """Check progression and cell identities again at the worker boundary."""
    from .contracts import SheetWindow
    from .native import require

    window = window or SheetWindow()
    sheet, first, count = window.sheet, window.first_row, window.row_count
    total, meta = result["sheet_count"], result["sheet"]
    require(
        type(total) is int
        and sheet <= total <= 1024
        and type(meta["index"]) is int
        and meta["index"] == sheet
        and meta["visibility"] in {"visible", "hidden", "veryHidden"}
        and isinstance(meta["title"], str)
        and meta["title"]
        and isinstance(result["cells"], list)
        and len(result["cells"]) <= MAX_CELLS,
        "invalid_output",
    )
    last = first - 1
    if result["rows"] is not None:
        start, last = result["rows"]
        require(
            type(start) is type(last) is int
            and start == first <= last <= min(first + count - 1, MAX_ROW),
            "invalid_output",
        )
    previous, size = (0, 0), 0
    for cell in result["cells"]:
        row, col = cell["row"], cell["column"]
        require(
            type(row) is type(col) is int
            and first <= row <= last
            and 1 <= col <= MAX_COLUMN
            and previous < (row, col)
            and cell["coordinate"] == _coordinate(row, col)
            and cell["type"] in TYPES
            and isinstance(cell["value"], str),
            "invalid_output",
        )
        previous = (row, col)
        size += len(cell["value"])
    require(
        type(result["characters"]) is int and size == result["characters"] <= MAX_CHARS,
        "invalid_output",
    )
    cursor = result["next_window"]
    if cursor is None:
        require(sheet == total, "invalid_output")
    else:
        following = SheetWindow.model_validate(cursor)
        require(
            cursor == following.model_dump()
            and following.row_count == count
            and (
                following.sheet == sheet
                and last >= first
                and following.first_row == last + 1
                or following.sheet == sheet + 1 <= total
                and following.first_row == 1
            ),
            "invalid_output",
        )
