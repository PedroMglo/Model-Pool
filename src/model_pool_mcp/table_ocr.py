"""Independent cell evidence for axis-aligned scanned grids."""

import subprocess

import numpy as np


def lines(mask):
    indexes = np.flatnonzero(mask.mean(axis=1) > 0.55)
    return [
        int(np.median(group))
        for group in np.split(indexes, np.flatnonzero(np.diff(indexes) > 3) + 1)
        if group.size
    ]


def grid(image, directory, language):
    ink = np.asarray(image.convert("L")) < 128
    ys, xs = lines(ink), lines(ink.T)
    if len(ys) < 3 or len(xs) < 3 or (len(ys) - 1) * (len(xs) - 1) > 40:
        return None
    if min(np.diff(xs)) < 24 or min(np.diff(ys)) < 20:
        return None
    import io

    lang = {"pt": "por", "en": "eng", "multilingual": "por+eng"}[language]
    rows = []
    for top, bottom in zip(ys, ys[1:]):
        row = []
        for left, right in zip(xs, xs[1:]):
            crop = image.crop((left + 4, top + 4, right - 4, bottom - 4))
            if np.asarray(crop.convert("L")).min() > 180:
                row.append("")
                continue
            buf = io.BytesIO()
            crop.save(buf, format="PNG")
            run = subprocess.run(
                ["tesseract", "stdin", "stdout", "--tessdata-dir", str(directory), "-l", lang, "--psm", "7"],
                input=buf.getvalue(),
                capture_output=True,
                timeout=4,
                check=True,
            )
            row.append(run.stdout.decode().strip()[:160])
        rows.append(row)
    return rows if any(any(row) for row in rows) else None


def supplement(file, directory, language):
    import pypdfium2 as pdf

    with pdf.PdfDocument(file) as document:
        if len(document) != 1:
            return []
        page = document[0]
        if page.get_textpage().count_chars() > 0:
            return []
        scale = min(2, 1800 / max(page.get_size()))
        rows = grid(page.render(scale=scale).to_pil(), directory, language)
        return [{"page": 1, "method": "ruled_grid_psm7", "rows": rows}] if rows else []
