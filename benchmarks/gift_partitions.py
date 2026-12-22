"""Inspect Arrow dimensions and official window counts in the isolated Q05 reader."""

import json
import math
from pathlib import Path

import pyarrow as pa
from check import HERE, digest, require
from gift_inventory import DATA, inventory

INDEX = HERE / "gift-files.json"


def batches(spec):
    path = DATA / "raw" / spec["file"]
    require(
        path.stat().st_size == spec["size"] and digest(path) == spec["sha256"],
        "Object mismatch",
    )
    with path.open("rb") as stream, pa.ipc.open_stream(stream) as reader:
        yield from reader


def inspect(key, spec):
    lengths = []
    frequencies = set()
    for batch in batches(spec):
        target = batch.column("target")
        require(
            pa.types.is_list(target.type) or pa.types.is_large_list(target.type),
            "List expected",
        )
        require(
            pa.types.is_floating(target.type.value_type)
            or pa.types.is_integer(target.type.value_type),
            "Scalar target",
        )
        lengths.extend(len(series) for series in target)
        frequencies.update(batch.column("freq").to_pylist())
    h = spec["horizon"]
    windows = (
        1
        if key.startswith("m4_")
        else min(20, max(1, math.ceil(0.1 * min(lengths) / h)))
    )
    return {
        "series": len(lengths),
        "min": min(lengths),
        "max": max(lengths),
        "frequencies": sorted(frequencies),
        "windows": windows,
        "origins": windows * len(lengths),
        "long_histories": sum(
            length - j * h > 1024 for length in lengths for j in range(1, windows + 1)
        ),
        "short_histories": sum(
            length - j * h < 5 for length in lengths for j in range(1, windows + 1)
        ),
    }


def run():
    spec = inventory()
    require(json.loads(INDEX.read_text()) == spec, "Configuration drift")
    return {
        "inventory": digest(INDEX),
        "reader": digest(Path(__file__)),
        "pyarrow": pa.__version__,
        "partitions": {
            k: inspect(k, v) for k, v in spec["entries"].items() if not v["excluded"]
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
