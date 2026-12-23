"""Regular native grid diagnostic. Public, known synthetic and negative pages."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from benchmarks.public_pdf_qualification import TABLE_SAMPLES, load, payload, run_asset
from tests.fixtures.knowledge.documents import GRID, generate, pdf_fixture


def synthetic(directory):
    generate(directory)
    yield "original", (directory / "combined.pdf").read_bytes(), 5, GRID
    for font in (9, 14, 20):
        for count in (3, 10):
            rows = [["Office", "Users", "Charge", "Account"]]
            rows.extend(
                [
                    [f"Room {i}", str(i), f"{2 * i} EUR", f"AB{i:03d}"]
                    for i in range(1, count)
                ]
            )
            commands = []
            for i, row in enumerate(rows):
                for j, val in enumerate(row):
                    commands.append(
                        f"BT /F1 {font} Tf {45 + 135 * j} {715 - 38 * i} Td ({val}) Tj ET"
                    )
            path = directory / "aligned.pdf"
            pdf_fixture(path, " ".join(commands).encode())
            yield f"aligned-{font}-{count}", path.read_bytes(), 1, rows
            path = directory / "irregular.pdf"
            pdf_fixture(path, " ".join(commands[:-1]).encode())
            yield f"incomplete-{font}-{count}", path.read_bytes(), 1, None
    yield "prose", (directory / "native.pdf").read_bytes(), 1, None


def compare(title, raw, page, reference):
    result, telemetry = run_asset(
        "read_page",
        "en",
        file_type="pdf",
        file_b64=payload(raw),
        page=page,
        page_order="rows",
        table_grid=True,
    )
    data = result.get("result") or {}
    table = data.get("table") or {}
    cells = table.get("cells", [])
    actual = {(c["row"][0], c["column"][0], c["text"]) for c in cells}
    if any(data["text"][cell["start"] : cell["end"]] != cell["text"] for cell in cells):
        raise ValueError("Invalid reference to original row text")
    if data and (data["page"] != page or result["execution"]["models_loaded"]):
        raise ValueError("Unexpected origin or model admission")
    row = {
        "case": title,
        "grid_status": data.get("grid_status", "unavailable"),
        "reason": data.get("grid_reason") or (result.get("error") or {}).get("code"),
        "returned": len(cells),
        **telemetry,
    }
    if reference:
        wanted = {
            (i, j, text)
            for i, values in enumerate(reference)
            for j, text in enumerate(values)
        }
        row.update(expected=len(wanted), matched=len(wanted & actual))
    return row


def evaluate(folder):
    with tempfile.TemporaryDirectory() as directory:
        rows = [compare(*sample) for sample in synthetic(Path(directory))]
    digests = {}
    for title in ("paperless-table", "complex-table", "echr-pt"):
        raw = load(folder, title)
        digests[title] = hashlib.sha256(raw).hexdigest()
        rows.append(
            compare(
                title,
                raw,
                5 if title == "echr-pt" else 1,
                TABLE_SAMPLES[title] if title == "paperless-table" else None,
            )
        )
    return {"sources": digests, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(evaluate(args.folder), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
