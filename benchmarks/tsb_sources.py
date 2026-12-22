"""Q03 public transfer strata. Validate byte ranges against the frozen ZIP index."""

import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from tsb_inventory import DATA, INDEX, extract

TRANSFER = HERE / "tsb-transfer-files.json"
SOURCES = {
    "TODS": {
        "license": "Apache-2.0",
        "url": "https://github.com/datamllab/tods/tree/benchmark",
    },
    "SMD": {"license": "MIT", "url": "https://github.com/NetManAIOps/OmniAnomaly"},
    "Exathlon": {
        "license": "Apache-2.0",
        "url": "https://github.com/exathlonbenchmark/exathlon",
    },
}


def ranges():
    verify()
    info = json.loads(INDEX.read_text())["U"]
    path = DATA / "U-index.part"
    require(digest(path) == info["index_sha256"], "Index")
    for filename, sha in info["manifests"].items():
        require(digest(DATA / filename) == sha, "Manifest")
    dev = set((DATA / "TSB-AD-U-Tuning.csv").read_text().splitlines()[1:])
    test = set((DATA / "TSB-AD-U-Eva-Full.csv").read_text().splitlines()[1:])
    with ZipFile(path) as z:
        entries = z.infolist()
        offset = info["bytes"] - path.stat().st_size
        for i, member in enumerate(entries):
            if member.is_dir():
                continue
            name = Path(member.filename).name
            number, source, *_ = name.split("_")
            if source not in SOURCES:
                continue
            require(number.isdigit() and (name in dev) != (name in test), "Group")
            begin = member.header_offset + offset
            stop = (
                entries[i + 1].header_offset if i + 1 < len(entries) else z.start_dir
            ) + offset
            require(
                0 <= begin < stop <= info["bytes"] and stop - begin < 1_000_000, "Range"
            )
            yield (
                member,
                {
                    "source": source,
                    "start": begin,
                    "end": stop - 1,
                    "local": f"U-{number}.part",
                    "split": "dev" if name in dev else "evaluation",
                },
            )


def payload(member, entry):
    raw = (DATA / entry["local"]).read_bytes()
    require(len(raw) == entry["end"] - entry["start"] + 1, "Length")
    return extract(member, raw)


def records(raw):
    reader = csv.reader(raw.decode("utf-8-sig").splitlines())
    require(next(reader) == ["Data", "Label"], "Header")
    return reader


def inventory():
    files = {}
    for member, entry in ranges():
        raw = payload(member, entry)
        n = 0
        for row in records(raw):
            require(len(row) == 2 and math.isfinite(float(row[0])), "Value")
            n += 1
        require(n >= 32 and member.filename not in files, "Population")
        files[member.filename] = {
            **entry,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "rows": n,
        }
    require(len(files) == 85, "Coverage")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "loader": digest(HERE / "tsb_inventory.py"),
        "base": digest(INDEX),
        "sources": SOURCES,
        "files": files,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["ranges"]:
        for member, r in ranges():
            path = DATA / r["local"]
            if path.exists() and path.stat().st_size == r["end"] - r["start"] + 1:
                payload(member, r)
                continue
            print(f"{r['start']}-{r['end']} {r['end'] - r['start'] + 1} {r['local']}")
    else:
        print(json.dumps(inventory(), indent=2, sort_keys=True))
