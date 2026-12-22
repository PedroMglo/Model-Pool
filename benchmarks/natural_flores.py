"""Cache the two licensed columns for the offline alignment session."""

import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq

BASE = Path(__file__).resolve().parents[1] / "artifacts/benchmarks"
PATH = BASE / "bitext/devtest-00000-of-00001.parquet"
SHA = "9afae9ab5d7c7de09565d69c7b685bb4f25c8299b75e46b9f9488bcf885edba5"


def main():
    if hashlib.sha256(PATH.read_bytes()).hexdigest() != SHA:
        raise ValueError("Source")
    columns = ["por_Latn", "eng_Latn"]
    table = pq.read_table(PATH, columns=columns).to_pydict()
    with (BASE / "v1/natural/flores.json").open("x") as f:
        json.dump(
            {
                "source": SHA,
                "reader": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "columns": [table[k] for k in columns],
            },
            f,
        )


if __name__ == "__main__":
    main()
