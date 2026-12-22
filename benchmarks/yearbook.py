"""Independent transfer to two BEA statistical reports. No XLSX access during capture."""

import asyncio
import json
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import bulletin
from bulletin_audit import protect
from bulletin_score import NUMBER, combine
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

DATA = HERE.parent / "artifacts/benchmarks/v1/bea"
PLAN = HERE / "yearbook-plan.json"
SOURCES = {
    "gdp": {
        "release": "2025-01-30",
        "pages": 17,
        "article": "https://www.bea.gov/news/2025/gross-domestic-product-4th-quarter-and-year-2024-advance-estimate",
        "file": "https://www.bea.gov/sites/default/files/2025-01/gdp4q24-adv",
        "tables": {
            "1": [43, 19],
            "2": [60, 19],
            "3": [72, 15],
            "4": [39, 19],
            "5": [42, 16],
            "6": [42, 16],
            "7": [20, 8],
            "8": [49, 8],
            "A": [12, 19],
            "B": [9, 19],
        },
    },
    "income": {
        "release": "2025-06-27",
        "pages": 10,
        "article": "https://www.bea.gov/news/2025/personal-income-and-outlays-may-2025",
        "file": "https://www.bea.gov/sites/default/files/2025-06/pi0525",
        "tables": {
            "1": [49, 8],
            "2": [45, 8],
            "3": [20, 8],
            "4": [15, 8],
            "5": [20, 8],
            "6": [6, 8],
            "7": [10, 8],
        },
    },
}
MODES = (
    "native",
    "raster",
    "agreement",
    "complement",
    "row",
    "column",
    "both",
    "guard_ocr",
    "raster_both",
)
HEADER = re.compile(r"^\s*(?:Appendix\s+)?Table\s+([1-9AB])\s*[.:]", re.IGNORECASE)
START = re.compile(r"^\s*(\d{1,2})\s+(.+)$")
HELPERS = (
    "yearbook.py",
    "yearbook_score.py",
    "bulletin.py",
    "bulletin_audit.py",
    "bulletin_score.py",
    "isolation_probe.py",
    "check.py",
    "disconnected_trial.py",
    "olm_review.py",
)


def pin():
    import pypdfium2 as pdf
    from openpyxl import __version__ as xlsx
    from PIL import __version__ as pillow

    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "yearbook", "Consumer")
    ocr = verify_artifacts("tesseract-fast")
    require(ocr["status"] == "ok", "OCR")
    return {
        "protocol": LOCK,
        "publisher": "U.S. Bureau of Economic Analysis",
        "terms": "https://www.bea.gov/help/faq/145",
        "sources": SOURCES,
        "files": {
            f"{k}.{suffix}": digest(DATA / f"{k}.{suffix}")
            for k in SOURCES
            for suffix in ("html", "pdf", "xlsx")
        },
        "helpers": {k: digest(HERE / k) for k in HELPERS},
        "engine": fingerprint(),
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "isolation": network(),
        "raster": [str(pdf.PYPDFIUM_INFO), str(pdf.PDFIUM_INFO), pillow, 3],
        "xlsx": xlsx,
        "ocr": ocr["revision"],
        "binary": digest(Path(shutil.which("tesseract"))),
        "policy": bulletin.POLICY,
        "case_seconds": bulletin.LIMIT,
        "modes": list(MODES),
        "primary": "both",
        "scope": "Two releases from one publisher. GDP table 1 for adapting the layout. All other numbered rows in all tables for evaluation. XLSX dimensions and row identifiers known. Exclude contents, headings, footnotes and nonnumeric placeholders from numeric denominators. No table to page map. Not C01.",
        "budget": "One document per case. Whole PDF, one native and one rendered OCR pass per page, no retries. MCP preview then analyze, CLI parity on first and last pages for both modes, OCR exclusion checks and PT/EN ask for native on both. Charge common reads once. Same upper budget. Score after sealing both reports.",
        "method": "Line numbers bound rows. Only unique rows of expected width. No supplied values. Baselines native and OCR separately, agreement and complement abstaining on conflicts. Transfer previous row, column and joint scale votes unchanged. Also guard only unilateral OCR with both votes and test missing native text. Preserve decimal precision. Primary metric correct eligible cells by exact numeric equality to XLSX, also accepted precision and coverage per table. Record wrong proposals on placeholders. Compare recovered, lost and common misses against native and complement. No promotion from joint evaluation.",
    }


def cell(token):
    token = token.replace("−", "-").replace("–", "-")
    if re.fullmatch(r"[.…]{2,}|—|--|N/A|NA", token):
        return None
    if not NUMBER.fullmatch(token):
        raise ValueError("Invalid numeric token")
    return token.replace(",", "")


def parse(lines, shape):
    height, width = shape
    for i, line in enumerate(lines):
        match = START.match(line)
        if not match:
            continue
        row = int(match[1])
        if not 1 <= row <= height:
            continue
        # A wrapped name may precede the values. Never join two numbered rows.
        fields = match[2].split()
        for extra in range(3):
            if extra:
                if (
                    i + extra >= len(lines)
                    or START.match(lines[i + extra])
                    or HEADER.match(lines[i + extra])
                ):
                    break
                fields.extend(lines[i + extra].split())
            # Some tables repeat the row number at the right margin.
            end = len(fields)
            if fields[-1] == str(row):
                end -= 1
            if end <= width or not re.search(
                "[A-Za-z]", " ".join(fields[: end - width])
            ):
                continue
            try:
                values = [cell(s) for s in fields[end - width : end]]
            except ValueError:
                continue
            yield row, i + 1, i + extra + 1, values
            break


def locate(pages, mode, tables):
    locations = defaultdict(list)
    candidates = defaultdict(list)
    for page in pages:
        if page[mode]["status"] != "ok":
            continue
        lines = page[mode]["text"].splitlines()
        keys = {m[1].upper() for line in lines if (m := HEADER.match(line))}
        if len(keys) != 1:
            continue
        key = keys.pop()
        if key not in tables:
            continue
        locations[key].append(page["page"])
        for row, first, last, values in parse(lines, tables[key]):
            candidates[key, row].append((page["page"], [first, last], values))
    found = {}
    for (key, row), choices in candidates.items():
        if len(choices) == 1:
            page, span, values = choices[0]
            for j, value in enumerate(values, 1):
                if value is not None:
                    found[key, row, j] = [(page, span, value)]
    return dict(locations), found


def methods(native, raster):
    common, union = combine(native, raster)
    guards = protect(union)
    mixed = {
        key: refs
        for key, refs in union.items()
        if key in native or key in guards["both"]
    }
    return {
        "native": native,
        "raster": raster,
        "agreement": common,
        "complement": union,
        **guards,
        "guard_ocr": mixed,
        "raster_both": protect(raster)["both"],
    }


def predictions(key):
    folder = DATA / key
    capture = json.loads((folder / "seal").read_text())
    spec = SOURCES[key]
    require(
        capture["plan"] == digest(PLAN) and len(capture["files"]) == spec["pages"],
        "Capture",
    )
    pages = []
    for n in range(1, spec["pages"] + 1):
        p = folder / f"{n}.json"
        require(digest(p) == capture["files"][p.name], "File drift")
        row = json.loads(p.read_text())
        require(row["page"] == n, "Coordinate drift")
        pages.append(row)
    positions = {}
    outputs = {}
    for mode in ("native", "raster"):
        positions[mode], outputs[mode] = locate(pages, mode, spec["tables"])
    proposals = methods(**outputs)
    return capture, pages, positions, proposals


def seal_predictions(key):
    started = time.monotonic()
    capture, _, positions, proposals = predictions(key)
    seconds = capture["seconds"] + time.monotonic() - started
    require(seconds < bulletin.LIMIT, "Budget")
    return {
        "capture": seal(capture),
        "positions": positions,
        "predictions": {k: seal(sorted(v.items())) for k, v in proposals.items()},
        "seconds": seconds,
    }


def run(key):
    require(key in SOURCES, "Unknown release")
    with patch.multiple(
        bulletin,
        DATA=DATA,
        PLAN=PLAN,
        N=SOURCES[key]["pages"],
        PDF=DATA / f"{key}.pdf",
        DEST=DATA / key,
        plan=pin,
    ):
        asyncio.run(bulletin.run())
    with (DATA / key / "decisions").open("x") as f:
        json.dump(seal_predictions(key), f, allow_nan=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        print(json.dumps(pin(), indent=2, allow_nan=False))
    elif len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        raise SystemExit("plan | gdp | income")
