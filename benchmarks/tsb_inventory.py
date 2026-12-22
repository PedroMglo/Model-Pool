"""Audit the complete TSB-AD file manifests before selecting any licensed source."""

import hashlib
import json
import struct
import zlib
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/Q03"
INDEX = HERE / "tsb-files.json"
REVISION = "303dffbfc11612995b17b06633f8c9d0ea0e38e5"
SIZES = {"U": 72900868, "M": 540383983}
EVALUATOR = "1fcddedf5ada1d5221f39ee568c7fddb9e7181bd7e1c19636c2cbecf40c97707"


def extract(info, raw):
    require(
        raw[:4] == b"PK\x03\x04"
        and info.compress_type == 8
        and info.file_size < 4_000_000,
        "Unexpected entry",
    )
    length, extra = struct.unpack_from("<HH", raw, 26)
    offset = 30 + length + extra
    require(
        raw[30 : 30 + length].decode() == info.filename
        and len(raw) == offset + info.compress_size,
        "Wrong range",
    )
    decoder = zlib.decompressobj(-15)
    payload = decoder.decompress(raw[offset:], info.file_size + 1)
    require(
        decoder.eof
        and len(payload) == info.file_size
        and zlib.crc32(payload) == info.CRC,
        "Bad CRC",
    )
    return payload


def inventory():
    verify()
    require(digest(DATA / "basic_metrics.py") == EVALUATOR, "VUS metric changed")
    result = {
        "lock": LOCK,
        "repository": "https://github.com/thedatumorg/TSB-AD",
        "revision": REVISION,
        "license_index": "https://thedatumorg.github.io/TSB-AD/",
        "metric": {
            "path": "TSB_AD/evaluation/basic_metrics.py",
            "sha256": EVALUATOR,
            "license": "Apache-2.0",
        },
        "acquired": {
            "MGAB": {
                "license": "CC0-1.0",
                "source": "https://github.com/MarkusThill/MGAB",
                "files": {},
            }
        },
    }
    for kind, size in SIZES.items():
        name = "TSB-AD-" + kind
        path = DATA / (kind + "-index.part")
        hashes = {}

        def names(suffix, name=name, hashes=hashes):
            part = DATA / (name + suffix + ".csv")
            hashes[part.name] = digest(part)
            values = part.read_text().splitlines()
            require(
                values[0] == "file_name" and len(set(values)) == len(values),
                "Duplicate inventory",
            )
            return set(values[1:])

        files = names("")
        dev = names("-Tuning")
        evaluation = names("-Eva-Full" if kind == "U" else "-Eva")
        if kind == "U":
            require(names("-Eva") <= evaluation, "Extra evaluation group")
        require(
            dev.isdisjoint(evaluation) and dev | evaluation == files,
            "Unreconciled splits",
        )
        with ZipFile(path) as archive:
            members = [i for i in archive.infolist() if not i.is_dir()]
        require(
            len(files) == len(members)
            and files == {Path(i.filename).name for i in members},
            "Archive changed",
        )
        for i, info in enumerate(members):
            entry = Path(info.filename).name
            if entry.split("_")[1] != "MGAB":
                continue
            start = info.header_offset + size - path.stat().st_size
            end = members[i + 1].header_offset + size - path.stat().st_size - 1
            local = DATA / ("MGAB-" + entry.split("_")[3] + ".part")
            raw = local.read_bytes()
            require(end - start + 1 == len(raw), "Range mismatch")
            payload = extract(info, raw)
            result["acquired"]["MGAB"]["files"][entry] = {
                "range": [start, end],
                "local": local.name,
                "part_sha256": digest(local),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "split": "dev" if entry in dev else "evaluation",
                "rows": len(payload.splitlines()) - 1,
                "channels": len(payload.splitlines()[0].split(b",")) - 1,
            }
        result[kind] = {
            "url": f"https://www.thedatum.org/datasets/{name}.zip",
            "bytes": size,
            "index_bytes": path.stat().st_size,
            "index_sha256": digest(path),
            "manifests": hashes,
            "total": len(files),
            "dev": len(dev),
            "evaluation": len(evaluation),
            "sources": dict(Counter(f.split("_")[1] for f in files)),
        }
    return result


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2, sort_keys=True))
