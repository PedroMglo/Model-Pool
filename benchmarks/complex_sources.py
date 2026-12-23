"""Reproducible, fictitious exhibition transfers. No data or code in the service."""

import argparse
import csv
import hashlib
import json
import subprocess
from pathlib import Path

COLUMNS = ["ticket", "date", "class", "pieces", "zone", "route", "note"]
# Independent source documents. Conflicts and omissions here are intentional.
MANIFEST = """6101 01-07 Stone 4 North London
6102 01-31 Silk 6 West Paris
6103 02-01 Stone 3 South Tokyo
6104 02-18 Glass 8 North Boston
6105 02-27 Silk 2 West Madrid
6106 03-01 Glass 7 South Dublin
6107 03-21 Glass 5 West London
6108 01-16 Stone 11 South Paris
6109 02-12 Silk 9 North Tokyo
6110 03-13 Stone 3 South Boston
6111 03-31 Silk 12 North Madrid
6112 01-09 Glass 6 West Dublin
6113 02-21 Iron 3 South London
6114 01-14 Wood 6 South Tokyo
6115 04-01 Stone 5 West Paris
6116 02-14 Glass 2 East London
6117 03-17 Glass 10 North Tokyo
6118 01-22 Silk 5 West London
6119 02-17 Stone 7 South Paris"""
RATES = (
    ("2026-01", [("Stone", 300), ("Silk", 480), ("Glass", 520)]),
    (
        "2026-02",
        [("Stone", 310), ("Silk", 465), ("Glass", 610), ("Iron", 900), ("Iron", 980)],
    ),
    ("2026-03", [("Stone", 360), ("Silk", 500), ("Glass", 600)]),
)
FEES = (
    "Handling period 2026-01. Add 85 cents per transfer.",
    "Handling period 2026-02. Add 125 cents per transfer.",
    "Handling period 2026-03. Add 155 cents per transfer.",
)
SURCHARGE = (
    "EXHIBITION   2026",
    "North surcharge 75 cents",
    "South surcharge 140 cents",
    "West surcharge 110 cents",
    "Add once per transfer",
)
CREDITS = (
    "Final notice 2026",
    "North credit 20 cents",
    "South credit 10 cents",
    "West credit 0 cents",
    "Deduct once per transfer",
)
SIGNS = (
    ("London", "Blue"),
    ("Paris", "Green"),
    ("Tokyo", "Red"),
    ("Boston", "Black"),
    ("Madrid", "White"),
    ("Dublin", "Gold"),
)
ANNOUNCEMENTS = (
    "For London, use the blue gate.",
    "For Paris, use the green gate.",
    "For Tokyo, use the red gate.",
    "For Boston, use the white gate.",
    "For Madrid, use the black gate.",
)
SIGN_SECONDS = 4


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def manifest(path):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for i, line in enumerate(MANIFEST.splitlines(), 1):
            ticket, date, *fields = line.split()
            writer.writerow(
                [f"EX-{ticket}", "2026-" + date, *fields, 'Entrega, piso 2\nAla "Azul"']
            )
            # Distractors share the leading digits and similar route names.
            for j in range(6):
                writer.writerow(
                    [
                        f"EX-{ticket}{j}",
                        "2026-" + date,
                        "Silk",
                        str(8 + j),
                        "North",
                        SIGNS[(i + j) % 6][0],
                        "Separate luggage",
                    ]
                )


def workbook(path):
    from openpyxl import Workbook

    book = Workbook()
    for i, (month, prices) in enumerate(RATES):
        sheet = book.create_sheet() if i else book.active
        sheet.title = month
        sheet.append(("class", "unit_cents", "note", "check"))
        for j, (product, amount) in enumerate(prices, 2):
            sheet.append((product, amount, "per piece", f"=B{j}*2"))
        for j in range(16):
            sheet.append((f"Stone-{j}", 50 + j, "per piece", "legacy handling"))
    book.save(path)


def handbook(path):
    from scripts.make_test_documents import write_pdf

    refs = " ".join(f"{n} 0 R" for n in range(4, 4 + 2 * len(FEES), 2))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{refs}] /Count {len(FEES)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for fee in FEES:
        content = (
            "BT /F1 16 Tf 48 701 Td (Exhibition handling procedure) Tj "
            f"0 -60 Td ({fee}) Tj 0 -45 Td "
            "(Apply the matching monthly price per piece.) Tj 0 -45 Td "
            "(Include both the zone surcharge and the credit.) Tj ET"
        ).encode("ascii")
        objects.extend(
            [
                (
                    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    b"/Resources << /Font << /F1 3 0 R >> >> "
                    + f"/Contents {len(objects) + 2} 0 R >>".encode()
                ),
                f"<< /Length {len(content)} >>\nstream\n".encode()
                + content
                + b"\nendstream",
            ]
        )
    write_pdf(path, objects)


def panel(lines, color="white", *, sign=False):
    from PIL import Image, ImageDraw

    from scripts.make_test_documents import fixture_font

    image = Image.new("RGB", (1280, 720) if sign else (1500, 900), color)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text(
            (image.width / 2, (i + 1) * image.height / (len(lines) + 1)),
            line,
            anchor="mm",
            fill="black" if color == "white" else "white",
            font=fixture_font(113 if sign else 72),
        )
    return image


def notices(folder):
    panel(SURCHARGE).save(folder / "notice.pdf", resolution=180)
    panel(CREDITS).save(folder / "credits.png")
    for i, (city, gate) in enumerate(SIGNS, 1):
        panel((city, f"Gate {gate}"), "white" if i % 2 else "#112050", sign=True).save(
            folder / f"board-{i}.png"
        )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-framerate",
            f"1/{SIGN_SECONDS}",
            "-i",
            str(folder / "board-%d.png"),
            "-an",
            "-r",
            "5",
            "-t",
            str(len(SIGNS) * SIGN_SECONDS),
            "-vf",
            "tpad=stop_mode=clone:stop_duration=4",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            str(folder / "arrivals.mp4"),
        ],
        check=True,
        timeout=60,
    )
    for i, sentence in enumerate(ANNOUNCEMENTS, 1):
        subprocess.run(
            [
                "espeak-ng",
                "-v",
                "en-us",
                "-s",
                "138",
                "-w",
                str(folder / f"radio-{i}.wav"),
                sentence,
            ],
            check=True,
            timeout=15,
        )


FILES = (
    "manifest.csv",
    "prices.xlsx",
    "handbook.pdf",
    "notice.pdf",
    "credits.png",
    "arrivals.mp4",
    *(f"radio-{i}.wav" for i in range(1, len(ANNOUNCEMENTS) + 1)),
)


def generate(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest(folder / "manifest.csv")
    workbook(folder / "prices.xlsx")
    handbook(folder / "handbook.pdf")
    notices(folder)
    (folder / "inventory.json").write_text(
        json.dumps({name: digest(folder / name) for name in FILES}, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-folder", type=Path, required=True)
    generate(parser.parse_args().new_folder)
