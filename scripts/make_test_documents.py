"""Generate synthetic, non-sensitive fixtures; requires Pillow (documents extra)."""

import argparse
from pathlib import Path


def fixture_font(size: int):
    from PIL import ImageFont

    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def make_documents(out: Path):
    from PIL import Image, ImageDraw

    out.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1400, 900), "white")
    draw = ImageDraw.Draw(image)
    font = fixture_font(52)
    for index, line in enumerate(
        ("MODEL POOL TEST", "Documento de teste", "Total: 123.45 EUR")
    ):
        draw.text((100, 120 + 130 * index), line, fill="black", font=font)
    image.save(out / "ocr.png")
    image.save(out / "scanned.pdf", resolution=150)
    make_native_pdf(out / "native.pdf")


def make_native_pdf(path: Path):
    # Minimal, one-page PDF with selectable text and valid cross-reference table.
    stream = b"BT /F1 24 Tf 72 720 Td (MODEL POOL TEST) Tj 0 -45 Td (Total: 123.45 EUR) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length "
        + str(len(stream)).encode()
        + b" >>\nstream\n"
        + stream
        + b"\nendstream",
    ]
    write_pdf(path, objects)


def write_pdf(path, objects):
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    path.write_bytes(pdf)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("artifacts/smoke-fixtures"))
    args = parser.parse_args()
    make_documents(args.out)
    print(f"Generated ocr.png, native.pdf and scanned.pdf in {args.out}")
