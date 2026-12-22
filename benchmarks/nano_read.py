"""Read the two text files or the separately acquired judgments, never both."""

import json
import sys
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1] / "artifacts/benchmarks/v1/nanoquora/data"


def rows(key, columns):
    table = pq.read_table(ROOT / key / "train-00000-of-00001.parquet", columns=columns)
    return list(zip(*(c.to_pylist() for c in table.columns), strict=True))


if __name__ == "__main__":
    if sys.argv[1:] == ["texts"]:
        data = {k: rows(k, ["_id", "text"]) for k in ("corpus", "queries")}
    elif sys.argv[1:] == ["labels"]:
        data = {"qrels": rows("qrels", ["query-id", "corpus-id"])}
    else:
        raise SystemExit("Expected texts or labels")
    print(json.dumps({"version": pyarrow.__version__, **data}))
