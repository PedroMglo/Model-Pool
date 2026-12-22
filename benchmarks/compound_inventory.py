"""Audit approved C02 development inputs and C03 test coordinates before scoring."""

import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1"
C02 = DATA / "C02"
C03 = DATA / "C03"
TABLE = C03 / "raw/data/structured_effects.parquet"
INDEX = HERE / "compound-files.json"
READER = DATA / "Q05/reader/bin/python"
REV = {
    "C02": "b46e51894f7a46adc51380f913f38229058e7534",
    "C03": "2136f1c16934c2b86bae2e5e8e6b0051aba92c8d",
}


def verified(folder, repo, license_id):
    metadata = json.loads((folder / "metadata.json").read_text())
    require(
        metadata["sha"] == REV[folder.name]
        and metadata["id"] == repo
        and metadata["cardData"]["license"] == license_id,
        "Data",
    )
    files = {}
    for entry in metadata["siblings"]:
        key = entry["rfilename"]
        path = folder / key if key in ("README.md", "LICENSE") else folder / "raw" / key
        require(path.resolve().is_relative_to(folder.resolve()), "Invalid path")
        if not path.is_file():
            continue
        require(
            key
            in (
                "README.md",
                "LICENSE",
                "data/tasks/dev.jsonl",
                "data/structured_effects.parquet",
            )
            or key.startswith("data/context/"),
            "Unexpected material",
        )
        require(path.stat().st_size == entry["size"], "Length")
        sha = digest(path)
        if entry.get("lfs"):
            require(sha == entry["lfs"]["sha256"], "Digest")
        else:
            raw = path.read_bytes()
            require(
                hashlib.sha1(
                    b"blob %d\0" % len(raw) + raw, usedforsecurity=False
                ).hexdigest()
                == entry["blobId"],
                "Blob",
            )
        files[key] = sha
    return {
        "revision": metadata["sha"],
        "source": repo,
        "license": license_id,
        "files": files,
    }


def development():
    record = verified(C02, "adyen/DABstep", "cc-by-4.0")
    require(len(record["files"]) == 10, "Context")
    tasks = [
        json.loads(line)
        for line in (C02 / "raw/data/tasks/dev.jsonl").read_text().splitlines()
    ]
    require(len({t["task_id"] for t in tasks}) == len(tasks) == 10, "Tasks")
    with (C02 / "raw/data/context/payments.csv").open() as stream:
        n = sum(1 for _ in stream) - 1
    metadata = json.loads((C02 / "metadata.json").read_text())
    (reserved,) = [
        f for f in metadata["siblings"] if f["rfilename"] == "data/tasks/all.jsonl"
    ]
    return {
        **record,
        "development": dict(Counter(t["level"] for t in tasks)),
        "payment_lines": n,
        "other_tasks": {
            "file": reserved["rfilename"],
            "bytes": reserved["size"],
            "git_blob": reserved["blobId"],
            "acquired": False,
        },
    }


def rows(targets=False):
    import pyarrow.parquet as pq

    columns = ["dataset", "term", "item_id", "window_id", "n_horizon"]
    columns += ["future"] if targets else ["history", "n_history", "frequency", "macro"]
    for batch in pq.ParquetFile(TABLE).iter_batches(batch_size=128, columns=columns):
        for r in batch.to_pylist():
            key = (r["dataset"], r["term"], r["item_id"], r["window_id"])
            yield key, r


def inputs(r):
    y = [x if x is not None and math.isfinite(x) else None for x in r["history"]]
    require(
        len(y) == r["n_history"] and len(y) <= 1024 and r["frequency"] == "D", "History"
    )
    tail = next((i for i, x in enumerate(reversed(y)) if x is None), len(y))
    lo, hi = json.loads(r["macro"])["level_range"]
    require(-1e9 <= lo < hi <= 1e9, "Range")
    return y, tail, [lo, hi]


def context():
    record = verified(C03, "Salesforce/GiftEvalCTX", "apache-2.0")
    require(len(record["files"]) == 2, "Only test data")
    groups = defaultdict(Counter)
    ids = set()
    for key, r in rows():
        require(key not in ids, "Duplicate")
        ids.add(key)
        group = groups[key[0]]
        group["all"] += 1
        if r["n_horizon"] > 30:
            group["excluded_horizon"] += 1
            continue
        require(r["n_horizon"] == 30, "Unexpected horizon")
        y, tail, _ = inputs(r)
        group["in_scope"] += 1
        group["gaps"] += None in y
        group["insufficient"] += tail < 5
        group["seasonal"] += tail >= 21
    require(len(ids) == 10000, "Population")
    return {**record, "groups": groups, "samples": len(ids)}


if __name__ == "__main__":
    verify()
    print(
        json.dumps(
            {
                "protocol": LOCK,
                "adapter": digest(Path(__file__)),
                "C02": development(),
                "C03": context(),
            },
            sort_keys=True,
            indent=2,
        )
    )
