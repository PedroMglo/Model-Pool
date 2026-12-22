"""Private CQADupStack reader. Project only titles, query strings and local IDs."""

import json
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq


def read(key, column):
    root = (
        Path(__file__).resolve().parents[1]
        / "artifacts/benchmarks/v1/cqa-mathematica/corpus/mathematica"
    )
    table = pq.read_table(
        root / key / f"{key}-00000-of-00001.parquet", columns=["_id", column]
    )
    return list(zip(table["_id"].to_pylist(), table[column].to_pylist(), strict=True))


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "version": pyarrow.__version__,
                "corpus": read("corpus", "title"),
                "queries": read("queries", "text"),
            }
        )
    )
