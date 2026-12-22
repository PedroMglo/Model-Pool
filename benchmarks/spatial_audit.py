"""Audit row-order choices with an independent renderer and examine horizontal continuations."""

import json
import re
import shutil
import subprocess
from collections import Counter
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import spatial_trial as trial
from check import HERE, LOCK, digest, require

RESULT = HERE / "results/spatial.json"
MONTHS = [
    "Jan.",
    "Feb.",
    "March",
    "April",
    "May",
    "June",
    "July",
    "Aug.",
    "Sept.",
    "Oct.",
    "Nov.",
    "Dec.",
]


def inspect_layout(text, spec):
    """Use the repeated right margin line number, not PDFium text sequence."""
    pages = text.rstrip("\f").split("\f")
    require(len(pages) == spec["pages"], "Page count")
    result = {}
    offset = Counter()
    for page, raw in enumerate(pages, 1):
        table = None
        headings = set()
        for line in raw.splitlines():
            match = re.match(r"^ +Table +(\d+)\.", line)
            if match:
                table = match[1]
                width = spec["tables"][table][1]
                n = width if width <= 12 else None
                start = 0
                continue
            if not table:
                continue
            fields = line.split()
            if width > 12 and fields and fields == MONTHS[: len(fields)]:
                n = len(fields)
                start = offset[table]
                offset[table] += n
                continue
            if m := re.match(r"^ *(\d{1,2}) +[A-Za-z]", line):
                headings.add((table, int(m[1]), start))
            if (
                not n
                or len(fields) < n + 1
                or not re.fullmatch(r"[1-9]\d?", fields[-1])
            ):
                continue
            r = int(fields[-1])
            right = fields[-n - 1 : -1]
            if not all(re.fullmatch(r"-?\d+(?:,\d{3})*(?:\.\d+)?", v) for v in right):
                continue
            for col, token in enumerate(right, 1):
                key = table, r, start + col
                require(key not in result, "Duplicate reference")
                result[key] = page, Decimal(token.replace(",", "")), start
        require(
            all(
                (t, i, s) in headings
                for (t, i, _), (p, _, s) in result.items()
                if p == page
            ),
            "Unconfirmed label",
        )
    return result


def continuations(pages, shapes):
    """Require consecutive years, exact calendar prefixes, unique complete rows and total width."""
    blocks = {}
    for p in pages:
        if p["rows"]["status"] != "ok":
            continue
        lines = p["rows"]["text"].splitlines()
        titles = [m[1] for l in lines if (m := trial.previous.HEADER.match(l))]
        if len(titles) != 1 or titles[0] not in shapes:
            continue
        t = titles[0]
        if shapes[t][1] <= 12:
            continue
        headers = [i for i, l in enumerate(lines) if re.fullmatch(r"\d{4}", l)]
        for idx, i in enumerate(headers):
            stop = headers[idx + 1] if idx + 1 < len(headers) else len(lines)
            header = [
                j for j in range(i + 1, stop) if lines[j].split()[:1] == MONTHS[:1]
            ]
            if len(header) != 1:
                return {}
            columns = lines[header[0]].split()
            if columns != MONTHS[: len(columns)]:
                return {}
            start = header[0] + 1
            rows = list(
                trial.study.parse(lines[start:stop], (shapes[t][0], len(columns)))
            )
            if [r[0] for r in rows] != list(range(1, shapes[t][0] + 1)):
                return {}
            saved = blocks.setdefault(t, [])
            year = int(lines[i])
            if saved and (saved[-1][0] + 1 != year or saved[-1][1] != 12):
                return {}
            for row, _, last, values in rows:
                if lines[start + last - 1].split()[-1] != str(row) or None in values:
                    return {}
            saved.append((year, len(columns), p["page"], rows))
    result = {}
    for table, parts in blocks.items():
        if sum(part[1] for part in parts) != shapes[table][1]:
            continue
        offset = 0
        for _, n, page, rows in parts:
            for i, _, _, values in rows:
                for j, v in enumerate(values, 1):
                    result[table, i, offset + j] = page, Decimal(v)
            offset += n
    return result


def verify_release(key, row):
    spec = trial.SOURCES[key]
    with patch.multiple(trial.study, DATA=trial.DATA, SOURCES=trial.SOURCES):
        gold = trial.score.labels(key)
    _, pages, answers, _ = trial.read(key)
    text = subprocess.run(
        ["pdftotext", "-layout", trial.DATA / f"{key}.pdf", "-"],
        check=True,
        capture_output=True,
        timeout=60,
    ).stdout.decode()
    layout = inspect_layout(text, spec)
    require(layout.keys() <= gold.keys(), "Layout")
    methods = {}
    for mode, cells in answers.items():
        confirmed = correct = wrong_page = 0
        for k, refs in cells.items():
            page, _, value = refs[0]
            correct += Decimal(value) == gold[k]
            if k in layout:
                wrong_page += layout[k][0] != page
                confirmed += layout[k][:2] == (page, Decimal(value))
        ref = row["evaluation"][mode]
        require(correct == ref["correct"] and len(cells) == ref["accepted"], "Score")
        methods[mode] = {
            "accepted": len(cells),
            "correct": correct,
            "confirmed": confirmed,
            "wrong_page": wrong_page,
        }
    extra = continuations(pages, spec["tables"])
    base = answers["conditional"]
    require(extra.keys() <= gold.keys() and not (base.keys() & extra.keys()), "Overlap")
    return {
        "eligible": len(gold),
        "layout_count": len(layout),
        "layout_correct": sum(v == gold[k] for k, (_, v, _) in layout.items()),
        "by_page": dict(sorted(Counter(p for p, _, _ in layout.values()).items())),
        "methods": methods,
        "exploratory": {
            "added": len(extra),
            "correct": sum(v == gold[k] for k, (_, v) in extra.items()),
            "confirmed": sum(
                k in layout and layout[k][:2] == v for k, v in extra.items()
            ),
            "pages": sorted({v[0] for v in extra.values()}),
        },
    }


def report():
    original = json.loads(RESULT.read_text())
    repeat = trial.report()
    for data in (original, repeat):
        for row in data["results"].values():
            require(0 < row.pop("seconds") < trial.LIMIT, "Time")
    require(original == repeat, "Score drift")
    return {
        "protocol": LOCK,
        "source": digest(RESULT),
        "adapter": digest(Path(__file__)),
        "pdftotext": digest(Path(shutil.which("pdftotext"))),
        "scope": "Poppler extraction compared with sealed proposals and the same XLSX score. Separate continuation analysis designed after scoring. No new MCP calls or promotions.",
        "results": {k: verify_release(k, v) for k, v in original["results"].items()},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
