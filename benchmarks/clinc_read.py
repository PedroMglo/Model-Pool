"""Read a single requested column from the pinned input, outside the MCP process."""

import json
import sys
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    split, column = sys.argv[1:]
    if split not in ("train", "test") or column not in ("text", "intent"):
        raise ValueError("Invalid column")
    folder = (
        Path(__file__).resolve().parents[1]
        / "artifacts/benchmarks/v1/clinc_oos/in/plus"
    )
    path = folder / f"{split}-00000-of-00001.parquet"
    table = pq.read_table(path, columns=[column])
    print(json.dumps([pyarrow.__version__, table.to_pydict()[column]]))
