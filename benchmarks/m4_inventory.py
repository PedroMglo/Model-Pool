"""Audit the five M4 strata in scope. Never parse holdout values here."""

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/Q04"
INDEX = HERE / "m4-files.json"
M3 = HERE.parent / "artifacts/m3_monthly_dataset.zip"
M3_PIN = "80b0c1c92b6273f12d346256d3ee29489a7b081823430ad8b3a1cc01e06ccafd"
SOURCES = {
    "yearly": (4656379, "796d222aa7cb85f554879ade460f2161", 23000, 6, 1),
    "quarterly": (4656410, "29c0b3c4533cee50fdffe814ea0d2617", 24000, 8, 4),
    "monthly": (4656480, "1e304a80fbd6fa93a3ce8360bd3eafa2", 48000, 18, 12),
    "weekly": (4656522, "7578a670dbcdaaf519aa01b3836f64d5", 359, 13, 1),
    "daily": (4656548, "a92adb385fe0aec3728e60bd6de29875", 4227, 14, 1),
}


def lines(path, member):
    with ZipFile(path) as archive:
        info = archive.getinfo(member)
        require(info.file_size < 200_000_000, "Unexpected archive")
        with archive.open(info) as stream:
            for raw in stream:
                if raw.strip() == b"@data":
                    break
            for raw in stream:
                key, _, values = raw.decode("latin-1").strip().split(":")
                yield key, values


def records(frequency, *, score=False):
    horizon = SOURCES[frequency][3]
    for i, (key, values) in enumerate(
        lines(DATA / f"{frequency}.zip", f"m4_{frequency}_dataset.tsf"), 1
    ):
        require(key == f"T{i}", "Unexpected ID")
        history, *targets = values.rsplit(",", horizon)
        yield (
            key,
            list(map(float, history.split(","))),
            list(map(float, targets)) if score else None,
        )


def blocks(values):
    for i in range(len(values) - 11):
        yield tuple(values[i : i + 12])


def inventory():
    verify()
    require(digest(M3) == M3_PIN, "Changed M3")
    seen = set()
    for _, values in lines(M3, "m3_monthly_dataset.tsf"):
        seen.update(blocks(list(map(float, values.split(",")))))
    files = {}
    for freq, (record, checksum, size, horizon, lag) in SOURCES.items():
        path = DATA / f"{freq}.zip"
        require(
            hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
            == checksum,
            "Incorrect archive",
        )
        lengths = []
        overlaps = []
        for key, history, _ in records(freq):
            lengths.append(len(history))
            if any(part in seen for part in blocks(history)):
                overlaps.append(key)
        require(len(lengths) == size, "Inventory")
        files[freq] = {
            "url": f"https://zenodo.org/records/{record}/files/m4_{freq}_dataset.zip?download=1",
            "bytes": path.stat().st_size,
            "md5": checksum,
            "sha256": digest(path),
            "count": size,
            "horizon": horizon,
            "mase_lag": lag,
            "train_range": [min(lengths), max(lengths)],
            "truncated": sum(n > 1024 for n in lengths),
            "possible_overlap_m3": overlaps,
        }
    return {
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "reference": "https://github.com/Mcompetitions/M4-methods/tree/6c1067e5a57161249b17289a565178dc7a3fb3ca",
        "credit": "Makridakis, Spiliotis and Assimakopoulos, M4 competition. Monash Time Series Forecasting Repository.",
        "license": "CC-BY-4.0",
        "archives": files,
        "excluded": {"hourly": {"count": 414, "horizon": 48}},
        "m3_monthly": M3_PIN,
        "screen": "Any 12 consecutive M4 train values equal to a block in M3 monthly. Unscaled, no holdout inspection.",
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
