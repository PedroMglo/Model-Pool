"""Cross-check extraction limits against the exact Office ZIP members."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require
from extraction_cutoff import DATA, POLICY, WORD
from office_cutoff import FOLDER, KINDS, LIMIT

RESULTS = HERE / "results"
REPORT = RESULTS / "office-cutoff.json"
SIZES = ("short", "long")


def read(path):
    return json.loads(path.read_text())


def counts(path):
    # Only for the six fixtures created locally by the two test programs.
    with ZipFile(path) as archive:
        files = archive.infolist()
        require(sum(x.file_size for x in files) < 8000000, "Unexpected fixture size")
        hits = {
            x.filename: archive.read(x).count(WORD.encode("ascii"))
            for x in files
            if x.filename.endswith(".xml")
        }
    return {k: v for k, v in hits.items() if v}


def verify(report):
    require(
        report["protocol"] == LOCK and report["adapter"] == digest(Path(__file__)),
        "Protocol",
    )
    for kind in ("docx", *KINDS):
        data = report["formats"][kind]
        original = data["baseline"]
        for rev, wheel in (("baseline", "alerts"), ("fixed", "bulletin")):
            trial = data[rev]
            docx = read(RESULTS / f"cut-{rev}.json")
            require(
                trial["net"]
                == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
                and trial["protocol"] == LOCK
                and trial["engine"] == docx["engine"]
                and trial["policy"] == POLICY
                and docx["adapter"] == digest(HERE / "extraction_cutoff.py"),
                "Study environment",
            )
            if kind == "docx":
                require(trial == docx, "Changed DOCX study")
            else:
                require(
                    trial["adapter"] == digest(HERE / "office_cutoff.py")
                    and trial["helper"] == docx["adapter"]
                    and trial["receipt"] == digest(RESULTS / f"delivery-{wheel}.json")
                    and 0 < trial["seconds"] <= trial["limit"] == LIMIT,
                    "Build or budget",
                )
            for size in SIZES:
                case = trial["cases"][size]
                require(
                    case["document"] == original["cases"][size]["document"]
                    and case["reference"]
                    == sum(data["xml_counts"][size].values())
                    == 2,
                    "Document or label mismatch",
                )
                long = size == "long"
                require(
                    (case["characters"] > 100000) == long
                    and case["layout"]["truncated"] is long
                    and case["layout"]["status"] == ("partial" if long else "ok"),
                    "Missing truncation signal",
                )
                for channel in ("layout", "literal", "pt", "en"):
                    r = case[channel]
                    require(
                        r["traced"]
                        and (
                            kind == "docx" or 0 < r["seconds"] <= POLICY["max_seconds"]
                        ),
                        "Trace or time",
                    )
                    if channel == "layout":
                        continue
                    if long and rev == "fixed":
                        require(
                            r["status"]
                            == ("error" if channel == "literal" else "abstain")
                            and r["count"] is None
                            and r["error"] == "input_limit",
                            "Unsafe count",
                        )
                    else:
                        require(
                            r["status"] == "ok" and r["count"] == (1 if long else 2),
                            "Original behaviour changed",
                        )


def report():
    formats = {}
    for kind in ("docx", *KINDS):
        folder = DATA if kind == "docx" else FOLDER
        rows = {
            rev: read(
                RESULTS / f"cut-{rev}.json"
                if kind == "docx"
                else FOLDER / f"{kind}-{rev}.json"
            )
            for rev in ("baseline", "fixed")
        }
        hits = {}
        for size in SIZES:
            p = folder / f"{size}.{kind}"
            require(
                digest(p) == rows["baseline"]["cases"][size]["document"],
                "Local fixture changed",
            )
            hits[size] = counts(p)
        formats[kind] = {**rows, "xml_counts": hits}
    out = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "formats": formats,
        "scope": "Synthetic regression. Two literal occurrences in each generated file. Only aggregate outputs and XML occurrence counts. The fixed release must withhold counts when extraction was truncated. No claims about parsing arbitrary Office files.",
    }
    verify(out)
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        verify(read(REPORT))
        print("Verified 3 formats, 2 sizes and 2 engine versions")
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, allow_nan=False))
    else:
        raise SystemExit("[--check]")
