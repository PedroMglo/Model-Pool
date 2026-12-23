"""One PDF page, using native text first, then bounded local OCR."""

import math
import re
import tempfile
import unicodedata
from pathlib import Path

from .errors import PoolError
from .extended import _file

MAX_ROWS = 2000


def valid_box(box):
    return (
        len(box) == 4
        and all(type(n) in (float, int) and math.isfinite(n) for n in box)
        and box[0] < box[2]
        and box[1] < box[3]
    )


def validate_rows(result, page):
    """Offsets refer to the returned text, not to the underlying PDF stream."""
    text = result["text"]
    lines = text.split("\n")
    rows = result["rows"]
    if not (
        result["method"] == "pdfium_rows"
        and result["page"] == page <= result["pages"]
        and result["truncated"] is False
        and 0 < len(lines) == len(rows) <= MAX_ROWS
        and len(text) <= 100000
    ):
        raise PoolError("invalid_output", "Invalid row result")
    start = 0
    for line, row in zip(lines, rows, strict=True):
        end = start + len(line)
        if not (
            line.strip()
            and row["start"] == start
            and row["end"] == end
            and valid_box(row["box"])
        ):
            raise PoolError("invalid_output", "Invalid row coordinates")
        start = end + 1


def row_text(words, *, table_grid=False):
    """Group horizontal words around a fixed line centre to avoid chaining rows."""
    lines = []
    anchor = size = 0.0
    for word, box in sorted(words, key=lambda w: -(w[1][1] + w[1][3])):
        x, y, right, top = box
        centre, height = (y + top) / 2, top - y
        if not lines or anchor - centre > 0.4 * min(size, height):
            anchor, size = centre, height
            lines.append([])
            if len(lines) > MAX_ROWS:
                raise PoolError("input_limit", "Too many rows on page")
        lines[-1].append((x, y, right, top, word))
    rows, output = [], []
    start = 0
    for line in lines:
        line.sort(key=lambda word: word[0])
        left, bottom, right, top, tokens = zip(*line, strict=True)
        text = " ".join(tokens)
        end = start + len(text)
        rows.append(
            {
                "start": start,
                "end": end,
                "box": [min(left), min(bottom), max(right), max(top)],
            }
        )
        output.append(text)
        start = end + 1
    text = "\n".join(output)
    if table_grid:
        from .pdf_grid import project_grid

        return text, rows, project_grid(lines, rows)
    return text, rows


def _generated_breaks_only(layer, chars, native, generated):
    """Some bounded reads elide PDFium-generated line breaks between cells."""
    cursor = 0
    i = len(chars) - len(chars.lstrip())
    end = len(chars.rstrip())
    while i < end:
        if cursor < len(native) and chars[i] == native[cursor]:
            cursor += 1
            i += 1
        elif (
            chars.startswith("\r\n", i)
            and generated(layer, i) == 1
            and generated(layer, i+1) == 1
        ):
            i += 2
        else:
            return False
    return cursor == len(native)


def ordered_text(page, layer, native, *, table_grid=False):
    from pypdfium2 import raw

    if not native:
        raise PoolError("empty_document", "Row order requires native text")
    if page.get_rotation() != 0:
        raise PoolError("unsupported_format", "Rotated page")
    # PDFium character indices can differ from offsets in the bounded string.
    # Row text remains strict. Grid projection can reconcile only a generated
    # CRLF omitted by the bounded read, never a user-authored character.
    chars = "".join(
        chr(raw.FPDFText_GetUnicode(layer, i)) for i in range(layer.count_chars())
    )
    different = chars.strip() != native
    if (different and not (
        table_grid and _generated_breaks_only(layer, chars, native, raw.FPDFText_IsGenerated)
    )) or any(
        unicodedata.bidirectional(c) in {"R", "AL", "AN", "RLE", "RLO", "RLI"}
        or (not c.isspace() and unicodedata.category(c) in {"Cc", "Cs"})
        for c in chars
    ):
        raise PoolError("unsupported_format", "Unsupported text mapping or direction")
    words = []
    for token in re.finditer(r"\S+", chars):
        boxes = []
        for i in range(*token.span()):
            box = layer.get_charbox(i, loose=True)
            if not valid_box(box) or raw.FPDFText_GetCharAngle(layer, i) != 0:
                raise PoolError("unsupported_format", "Unsupported character geometry")
            boxes.append(box)
        left, bottom, right, top = zip(*boxes, strict=True)
        words.append((token[0], (min(left), min(bottom), max(right), max(top))))
    projected = row_text(words, table_grid=table_grid)
    if different:
        projected[2]["mapping"] = "reconciled_generated_breaks"
    return projected


def read_page(job):
    import pypdfium2 as pdf

    data = job["inputs"]
    page_number = data["page"]
    with tempfile.TemporaryDirectory() as tmp:
        path = (
            Path(job["local_file"])
            if job.get("local_file")
            else _file(data, tmp, {"pdf"})
        )
        with pdf.PdfDocument(path) as doc:
            if job["capability"] == "count_pages":
                return {"pages": len(doc)}
            if page_number > len(doc):
                raise PoolError("invalid_input", "Page number exceeds document length")
            page = doc[page_number - 1]
            layer = page.get_textpage()
            if layer.count_chars() > 100000:
                raise PoolError("invalid_input", "Page text exceeds 100k chars")
            text = layer.get_text_bounded().strip()
            if data.get("page_order") == "rows":
                grid = data.get("table_grid", False)
                text, rows, *extra = ordered_text(page, layer, text, table_grid=grid)
                return {
                    "method": "pdfium_rows",
                    "page": page_number,
                    "pages": len(doc),
                    "text": text,
                    "rows": rows,
                    **(extra[0] if grid else {}),
                    "truncated": False,
                    "limitations": [
                        "Approximate horizontal rows, left to right. Columns may merge. Native text only. Boxes use PDF canvas coordinates.",
                        *(["Table boundaries are inferred from whitespace and repeated left edges. No header or merged-cell semantics."] if grid else []),
                    ],
                }
            if data.get("page_order") == "scan":
                from .document_scan import scan_page

                return scan_page(job, page, text, len(doc))
            method = "pdfium_text"
            include_images = job.get("options", {}).get("include_image_text")
            if not text or include_images:
                from .media import recognize

                if "ocr" not in job["providers"]:
                    raise PoolError(
                        "model_unavailable",
                        "Raster page requires admitted OCR provider",
                    )
                scale = min(3, 2400 / max(page.get_size()))
                image = page.render(scale=scale).to_pil()
                job["used"] = ["ocr"]
                raster = recognize(
                    image, job["providers"]["ocr"], job["language"], limit=100001
                )
                if text and raster:
                    # Keep only additional lines to avoid counting exact duplicates.
                    known = {" ".join(line.split()) for line in text.splitlines()}
                    more = [
                        line
                        for line in raster.splitlines()
                        if " ".join(line.split()) not in known
                    ]
                    text = "\n".join([text, *more])
                    method = "pdfium_text_and_tesseract"
                elif not text:
                    text = raster
                    method = "tesseract"
            if not text:
                raise PoolError(
                    "empty_document", "No text recovered from selected page"
                )
            return {
                "method": method,
                "page": page_number,
                "pages": len(doc),
                "text": text[:100000],
                "truncated": len(text) > 100000,
                "limitations": [
                    "Full-page OCR may duplicate or misread native lines. No layout inference."
                    if include_images
                    else "One page only. Native text can omit image content. No layout or table inference."
                ],
            }
