"""Small synthetic PDFs with known page content and table cells."""

import io
from pathlib import Path

from scripts.make_test_documents import fixture_font, make_documents, write_pdf

PT = "MODEL POOL TEST Documento de teste Total: 123.45 EUR"
NATIVE = "MODEL POOL TEST Total: 123.45 EUR"
EN = "OPENING NOTICE The pool opens at eight on Saturdays"
GRID = [
    ["Item", "Quantity", "Total"],
    ["Pencils", "4", "12 EUR"],
    ["Paper", "3", "9 EUR"],
]


def pdf_fixture(path, stream, image=None):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
            b"<< /Font << /F1 4 0 R >> /XObject << /Im 6 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    if image is not None:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG")
        data = buffer.getvalue()
        objects.append(
            (
                f"<< /Type /XObject /Subtype /Image /ColorSpace /DeviceRGB "
                f"/BitsPerComponent 8 /Filter /DCTDecode /Width {image.width} "
                f"/Height {image.height} /Length {len(data)} >>\nstream\n"
            ).encode()
            + data
            + b"\nendstream"
        )
    else:
        objects[2] = objects[2].replace(b"/XObject << /Im 6 0 R >> ", b"")
    write_pdf(path, objects)


def generate(directory):
    import pypdfium2 as pdf
    from PIL import Image, ImageDraw

    directory = Path(directory)
    make_documents(directory)
    raster = Image.new("RGB", (1400, 800), "white")
    draw = ImageDraw.Draw(raster)
    font = fixture_font(65)
    draw.text((120, 110), "The pool opens at eight", font=font, fill="black")
    draw.text((120, 245), "on Saturdays", font=font, fill="black")
    pdf_fixture(
        directory / "hybrid.pdf",
        (
            b"BT /F1 28 Tf 64 690 Td (OPENING NOTICE) Tj ET "
            b"q 540 0 0 300 36 310 cm /Im Do Q"
        ),
        raster,
    )
    full = Image.new("RGB", (1400, 1800), "white")
    draw = ImageDraw.Draw(full)
    font = fixture_font(38)
    lines = [
        "Opening hours and safety information",
        "The pool opens at eight on Saturdays.",
        "Tickets are available at the front desk.",
        "Please leave large bags in the lockers.",
        "The library closes at five on Mondays.",
        "Return the borrowed books by the due date.",
        "Use the south entrance during the winter.",
        "Ask a member of staff for further help.",
    ]
    for index, value in enumerate(lines * 3):
        draw.text((70, 70 + 68 * index), value, font=font, fill="black")
    full.rotate(90, expand=True).save(directory / "rotated.pdf", resolution=180)
    full.rotate(3, expand=True, fillcolor="white").save(
        directory / "skewed.pdf", resolution=180
    )
    pdf_fixture(directory / "blank.pdf", b"")
    grid = ["1 w 55 425 480 165 re S"]
    grid += [f"{x} 425 m {x} 590 l S" for x in (215, 375)]
    grid += [f"55 {y} m 535 {y} l S" for y in (480, 535)]
    for i, row in enumerate(GRID):
        for j, value in enumerate(row):
            grid.append(
                f"BT /F1 22 Tf {65 + 160 * j} {555 - 55 * i} Td ({value}) Tj ET"
            )
    pdf_fixture(directory / "table.pdf", " ".join(grid).encode())
    with pdf.PdfDocument.new() as combined:
        for name in (
            "native.pdf",
            "scanned.pdf",
            "blank.pdf",
            "hybrid.pdf",
            "table.pdf",
        ):
            with pdf.PdfDocument(directory / name) as document:
                combined.import_pages(document)
        combined.save(directory / "combined.pdf")
    return " ".join(lines * 3)
