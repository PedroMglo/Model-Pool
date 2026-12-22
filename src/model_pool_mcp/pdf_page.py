"""One PDF page, using native text first, then bounded local OCR."""

import tempfile
from pathlib import Path

from .contracts import PoolError
from .extended import _file


def read_page(job):
    import pypdfium2 as pdf

    data = job["inputs"]
    page_number = data["page"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(job["local_file"]) if job.get("local_file") else _file(data, tmp, {"pdf"})
        with pdf.PdfDocument(path) as doc:
            if page_number > len(doc):
                raise PoolError("invalid_input", "Page number exceeds document length")
            page = doc[page_number - 1]
            layer = page.get_textpage()
            if layer.count_chars() > 100000:
                raise PoolError("invalid_input", "Page text exceeds 100k chars")
            text = layer.get_text_bounded().strip()
            method = "pdfium_text"
            if not text:
                from .media import recognize

                if "ocr" not in job["providers"]:
                    raise PoolError("model_unavailable", "Raster page requires admitted OCR provider")
                scale = min(3, 2400 / max(page.get_size()))
                image = page.render(scale=scale).to_pil()
                text = recognize(image, job["providers"]["ocr"], job["language"], limit=100001)
                method = "tesseract"
            if not text:
                raise PoolError("empty_document", "No text recovered from selected page")
            return {
                "method": method,
                "page": page_number,
                "pages": len(doc),
                "text": text[:100000],
                "truncated": len(text) > 100000,
                "limitations": [
                    "One page only. Native text can omit image content. No layout or table inference."
                ],
            }
