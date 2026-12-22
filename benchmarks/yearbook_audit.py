"""Verify references directly in the XML and locate table titles with Poppler."""

import json
import re
import shutil
import subprocess
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import yearbook as study
import yearbook_score as score
from bulletin_audit import close_enough
from check import HERE, LOCK, digest, require

RESULT = HERE / "results/yearbook.json"


def workbook(key):
    from defusedxml.ElementTree import fromstring

    tables = study.SOURCES[key]["tables"]
    gold = {}
    with ZipFile(study.DATA / f"{key}.xlsx") as z:

        def xml(path):
            info = z.getinfo(path)
            require(info.file_size < 5000000, "Unexpected sheet size")
            return fromstring(z.read(info), forbid_dtd=True)

        rels = {r.get("Id"): r.get("Target") for r in xml("xl/_rels/workbook.xml.rels")}
        for sheet in xml("xl/workbook.xml").findall("{*}sheets/{*}sheet"):
            match = re.fullmatch(r"(?:Appendix )?Table ([A-B1-9])", sheet.get("name"))
            if not match:
                require(sheet.get("name") == "Contents", "Unexpected sheet")
                continue
            table = match[1]
            height, width = tables[table]
            target = rels[
                sheet.attrib[
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                ]
            ]
            require(
                re.fullmatch(r"worksheets/sheet\d+.xml", target), "Unexpected worksheet"
            )
            for row in xml("xl/" + target).findall("{*}sheetData/{*}row"):
                fields = {}
                for cell in row.findall("{*}c"):
                    address = re.fullmatch(r"([A-Z]+)(\d+)", cell.get("r"))
                    require(
                        address
                        and address[2] == row.get("r")
                        and address[1] not in fields,
                        "Duplicate cell",
                    )
                    raw = cell.findtext("{*}v")
                    fields[address[1]] = (
                        Decimal(raw)
                        if raw is not None and cell.get("t", "n") == "n"
                        else None
                    )
                if fields.get("A") is None:
                    continue
                number = int(fields["A"])
                require(1 <= number <= height and number == fields["A"], "Row id")
                for j in range(1, width + 1):
                    position = (table, number, j)
                    col = chr(ord("B") + j)
                    require(position not in gold and col in fields, "Missing cell")
                    gold[position] = fields[col]
    require(len(gold) == sum(i * j for i, j in tables.values()), "Reference population")
    return gold


def pages(key):
    document = study.DATA / f"{key}.pdf"
    text = subprocess.run(
        ["pdftotext", "-layout", document, "-"],
        check=True,
        capture_output=True,
        timeout=60,
    ).stdout.decode()
    parts = text.rstrip("\f").split("\f")
    require(len(parts) == study.SOURCES[key]["pages"], "Unexpected page count")
    result = defaultdict(dict)
    for page, raw in enumerate(parts, 1):
        blocks = re.split(
            r"^ *(?:Appendix +)?Table +([A-B1-9])\.", raw, flags=re.MULTILINE
        )
        for table, block in zip(blocks[1::2], blocks[2::2], strict=True):
            for label in re.findall(
                r"^ *([1-9]\d?) +(?:[A-Za-z]|-?\d+\.\d)", block, flags=re.MULTILINE
            ):
                row = int(label)
                require(row not in result[table], "Duplicate PDF row")
                result[table][row] = page
    require(set(result) == set(study.SOURCES[key]["tables"]), "Missing PDF table")
    for table, (height, _) in study.SOURCES[key]["tables"].items():
        require(
            sorted(result[table]) == list(range(1, height + 1)), "Incomplete PDF rows"
        )
    return dict(result)


def audit(key, data):
    proof, _, _, outputs = score.read(key)
    require(proof == data["proof"], "Decision identity")
    raw, gold = workbook(key), score.labels(key)
    require(raw.keys() == gold.keys(), "XML reference coordinates")
    differences = {p for p in raw if raw[p] != gold[p]}
    require(
        all(
            raw[p] is not None
            and gold[p] is not None
            and float(raw[p]) == float(gold[p])
            for p in differences
        ),
        "XML reference mismatch",
    )
    mapping = pages(key)
    by_page = defaultdict(int)
    for (table, row, _), v in raw.items():
        if v is not None:
            by_page[mapping[table][row]] += 1
    stats = {}
    for name, answers in outputs.items():
        total = right = extra = bad_page = raw_exact = displayed = changed = 0
        for table in mapping:
            by_table = {p: v for p, v in answers.items() if p[0] == table}
            eligible = {p for p, v in gold.items() if p[0] == table and v is not None}
            correct = wrong = unknown = 0
            for pos, refs in by_table.items():
                if pos not in eligible:
                    unknown += 1
                elif all(Decimal(item[2]) == gold[pos] for item in refs):
                    correct += 1
                else:
                    wrong += 1
            r = data["tables"][table]["methods"][name]
            require(
                (correct, wrong, unknown)
                == (r["correct"], r["wrong"], r["on_missing"]),
                "Unreconciled values",
            )
            if (key, table) == ("gdp", "1"):
                continue
            for pos, refs in by_table.items():
                if pos not in eligible:
                    continue
                if any(p != mapping[table][pos[1]] for p, _, _ in refs):
                    bad_page += 1
                exact = all(Decimal(item[2]) == raw[pos] for item in refs)
                raw_exact += exact
                changed += exact != (Decimal(refs[0][2]) == gold[pos])
                displayed += all(
                    close_enough(item[2], format(raw[pos], "f")) for item in refs
                )
            right += correct
            total += correct + wrong
            extra += unknown
        stats[name] = {
            "accepted": total,
            "correct": right,
            "on_missing": extra,
            "wrong_page": bad_page,
            "xml_exact": raw_exact,
            "xml_decision_changes": changed,
            "xml_within_display_step_half": displayed,
        }
    return {
        "numeric": sum(v is not None for v in gold.values()),
        "all": len(gold),
        "xml_decimal_differences": len(differences),
        "pages": {k: sorted(set(v.values())) for k, v in mapping.items()},
        "numeric_by_page": dict(sorted(by_page.items())),
        "methods": stats,
    }


def report():
    data = json.loads(RESULT.read_text())
    plan = data["receipt"]
    require(
        plan == json.loads(study.PLAN.read_text())
        and plan["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and all(digest(study.DATA / k) == v for k, v in plan["files"].items()),
        "Receipt",
    )
    return {
        "source": digest(RESULT),
        "adapter": digest(Path(__file__)),
        "protocol": LOCK,
        "pdftotext": digest(Path(shutil.which("pdftotext"))),
        "scope": "Independent workbook parsing and PDF page checks on sealed proposals. Same publisher, no independent check of the underlying economic measurements.",
        "results": {k: audit(k, v) for k, v in data["results"].items()},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
