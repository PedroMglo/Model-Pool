"""Inspect licensed multichannel TSB-AD ranges without reading labels."""

import csv
import hashlib
import io
import json
import math
import struct
import sys
import zlib
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from tsb_inventory import DATA, INDEX

MANIFEST = HERE / "tsb-channel-files.json"
SOURCES = {
    "PSM": ["CC-BY-4.0", "https://github.com/eBay/RANSynCoders"],
    "GECCO": ["CC-BY-4.0", "https://zenodo.org/records/3884398"],
    "CATSv2": ["CC-BY-4.0", "https://zenodo.org/records/8338435"],
    "Exathlon": ["Apache-2.0", "https://github.com/exathlonbenchmark/exathlon"],
    "Genesis": [
        "CC-BY-NC-SA-4.0",
        "https://www.kaggle.com/inIT-OWL/genesis-demonstrator-data-for-machine-learning",
    ],
}


def ranges():
    verify()
    inventory = json.loads(INDEX.read_text())
    for kind in ("M", "U"):
        info = inventory[kind]
        index = DATA / f"{kind}-index.part"
        require(digest(index) == info["index_sha256"], "Archive index")
        for f, h in info["manifests"].items():
            require(digest(DATA / f) == h, "Manifest")
        base = "TSB-AD-" + kind
        dev = set((DATA / (base + "-Tuning.csv")).read_text().splitlines()[1:])
        suffix = "-Eva.csv" if kind == "M" else "-Eva-Full.csv"
        test = set((DATA / (base + suffix)).read_text().splitlines()[1:])
        with ZipFile(index) as z:
            members = z.infolist()
            offset = info["bytes"] - index.stat().st_size
            for i, member in enumerate(members):
                if member.is_dir():
                    continue
                filename = Path(member.filename).name
                number, source, *_ = filename.split("_")
                if source not in SOURCES or (kind == "U" and source != "CATSv2"):
                    continue
                begin = member.header_offset + offset
                end = (
                    members[i + 1].header_offset
                    if i + 1 < len(members)
                    else z.start_dir
                ) + offset
                require(
                    number.isdigit() and (filename in dev) != (filename in test),
                    "Group",
                )
                require(
                    0 <= begin < end <= info["bytes"]
                    and end - begin < 47_000_000
                    and member.file_size < 110_000_000,
                    "Range",
                )
                yield (
                    member,
                    {
                        "source": source,
                        "kind": kind,
                        "start": begin,
                        "end": end - 1,
                        "local": f"{kind}-{number}.part",
                        "split": "dev" if filename in dev else "evaluation",
                    },
                )


def payload(member, entry):
    raw = (DATA / entry["local"]).read_bytes()
    require(
        len(raw) == entry["end"] - entry["start"] + 1
        and raw[:4] == b"PK\x03\x04"
        and member.compress_type == 8,
        "Member",
    )
    length, extra = struct.unpack_from("<HH", raw, 26)
    offset = 30 + length + extra
    require(
        raw[30 : 30 + length].decode() == member.filename
        and len(raw) == offset + member.compress_size,
        "Range mismatch",
    )
    decoder = zlib.decompressobj(-15)
    value = decoder.decompress(raw[offset:], member.file_size + 1)
    require(
        decoder.eof
        and len(value) == member.file_size
        and not decoder.unused_data
        and zlib.crc32(value) == member.CRC,
        "Payload",
    )
    return value


def records(raw):
    stream = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="")
    reader = csv.reader(stream)
    names = next(reader)
    require(names[-1] == "Label" and len(set(names)) == len(names), "Columns")
    return len(names) - 1, reader


def inventory():
    files = {}
    for member, entry in ranges():
        payload_bytes = payload(member, entry)
        width, stream = records(payload_bytes)
        n = 0
        out_of_bounds = 0
        for row in stream:
            values = [float(x) for x in row[:-1]]
            require(
                len(row) == width + 1 and all(map(math.isfinite, values)),
                "Features",
            )
            out_of_bounds += any(abs(x) > 1e9 for x in values)
            n += 1
        require(
            1 <= width <= 32 and n >= 32 and member.filename not in files, "Coverage"
        )
        files[member.filename] = {
            **entry,
            "rows": n,
            "channels": width,
            "out_of_bounds": out_of_bounds,
            "sha256": hashlib.sha256(payload_bytes).hexdigest(),
        }
    require(len(files) == 37, "Scope")
    return {
        "protocol": LOCK,
        "base": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "sources": SOURCES,
        "files": files,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["ranges"]:
        for _, r in ranges():
            path = DATA / r["local"]
            if not path.exists():
                print(
                    f"{r['start']}-{r['end']} {r['end'] - r['start'] + 1} {path.name}"
                )
    else:
        print(json.dumps(inventory(), indent=2, sort_keys=True))
