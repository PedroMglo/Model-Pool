"""Cross-check sealed native values against Poppler layout and raw workbook decimals."""

import json
import re
import shutil
import subprocess
from collections import Counter
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import yearbook_transfer as trial
from check import HERE, LOCK, digest, require

RESULT = HERE / "results/yearbook-transfer.json"


def values():
    from defusedxml.ElementTree import fromstring

    result = {}
    with ZipFile(trial.DATA / "prior.xlsx") as book:

        def xml(path):
            require(book.getinfo(path).file_size < 5000000, "XML size")
            return fromstring(book.read(path), forbid_dtd=True)

        targets = {
            r.attrib["Id"]: r.attrib["Target"]
            for r in xml("xl/_rels/workbook.xml.rels")
        }
        for sheet in xml("xl/workbook.xml").findall("{*}sheets/{*}sheet"):
            if sheet.attrib["name"] == "Contents":
                continue
            title = re.fullmatch(r"Table ([1-9]\d?)", sheet.attrib["name"])
            table = title[1]
            height, width = trial.TABLES[table]
            rel = sheet.attrib[
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            ]
            target = targets[rel]
            require(re.fullmatch(r"worksheets/sheet\d+.xml", target), "Worksheet")
            for row in xml("xl/" + target).findall("{*}sheetData/{*}row"):
                cells = {
                    c.attrib["r"]: Decimal(c.findtext("{*}v"))
                    for c in row.findall("{*}c")
                    if c.get("t", "n") == "n" and c.findtext("{*}v")
                }
                index = row.attrib["r"]
                number = cells.get("A" + index)
                if number is None:
                    continue
                require(number == int(number) and 1 <= number <= height, "Row")
                for i in range(1, width + 1):
                    pos = (table, int(number), i)
                    require(pos not in result, "Duplicate reference")
                    result[pos] = cells[chr(66 + i) + index]
    return result


def locate(text):
    pages = text.rstrip("\f").split("\f")
    require(len(pages) == trial.N, "Page count")
    result = {}
    for page, raw in enumerate(pages, 1):
        table = None
        headings = set()
        for line in raw.splitlines():
            match = re.match(r"^ +Table +(\d+)\.", line)
            if match:
                table = match[1]
                continue
            if table is None:
                continue
            start = re.match(r"^ *(\d{1,2}) +[A-Za-z]", line)
            if start:
                headings.add((table, int(start[1])))
            fields = line.split()
            if len(fields) < 9 or not re.fullmatch(r"[1-9]\d?", fields[-1]):
                continue
            row = int(fields[-1])
            if not all(
                re.fullmatch(r"-?\d+(?:,\d{3})*(?:\.\d+)?", v) for v in fields[-9:-1]
            ):
                continue
            for i, token in enumerate(fields[-9:-1], 1):
                k = (table, row, i)
                require(k not in result, "Duplicate PDF cell")
                result[k] = (page, Decimal(token.replace(",", "")))
        require(
            all(
                (t, i) in headings for (t, i, _), (p, _) in result.items() if p == page
            ),
            "Unconfirmed label",
        )
    return result


def report():
    original = json.loads(RESULT.read_text())
    repeated = trial.report()
    require(
        0 < repeated.pop("seconds") <= trial.bulletin.LIMIT
        and 0 < original.pop("seconds") <= trial.bulletin.LIMIT
        and original == repeated,
        "Unreconciled score",
    )
    proof, _, outputs = trial.read()
    require(proof["predictions"] == repeated["predictions"], "Decision drift")
    with patch.dict(trial.study.SOURCES, prior={"tables": trial.TABLES}):
        gold = trial.score.labels("prior")
    raw = values()
    require(
        raw.keys() == gold.keys()
        and all(float(v) == float(gold[k]) for k, v in raw.items()),
        "Reference mismatch",
    )
    text = subprocess.run(
        ["pdftotext", "-layout", trial.PDF, "-"],
        check=True,
        capture_output=True,
        timeout=60,
    ).stdout.decode()
    layout = locate(text)
    require(layout.keys() <= gold.keys(), "Extra PDF entries")
    stats = {}
    for mode, answers in outputs.items():
        stats[mode] = {
            "accepted": len(answers),
            "xml_exact": sum(
                Decimal(refs[0][2]) == raw[p] for p, refs in answers.items()
            ),
            "unconfirmed": len(answers.keys() - layout.keys()),
            "page_and_value": sum(
                layout.get(p) == (refs[0][0], Decimal(refs[0][2]))
                for p, refs in answers.items()
            ),
        }
    return {
        "protocol": LOCK,
        "source": digest(RESULT),
        "adapter": digest(Path(__file__)),
        "pdftotext": digest(Path(shutil.which("pdftotext"))),
        "xml_decimal_differences": sum(v != gold[k] for k, v in raw.items()),
        "layout_count": len(layout),
        "layout_correct": sum(v == gold[k] for k, (_, v) in layout.items()),
        "layout_by_table": dict(Counter(t for t, _, _ in layout)),
        "results": stats,
        "scope": "Independent extraction on the same PDF and XLSX. Diagnostic after scoring. No new MCP calls or additional accepted decisions.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
