"""Read the same English queries, this time including the document body."""

import json
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    data = {"version": pyarrow.__version__}
    root = (
        Path(__file__).resolve().parents[1]
        / "artifacts/benchmarks/v1/cqa-english/corpus/english"
    )
    for k, fields in (
        ("queries", ["_id", "text"]),
        ("corpus", ["_id", "title", "text"]),
    ):
        columns = pq.read_table(
            root / k / f"{k}-00000-of-00001.parquet", columns=fields
        ).to_pydict()
        data[k] = list(zip(*(columns[name] for name in fields), strict=True))
    print(json.dumps(data))
