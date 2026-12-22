"""Read only SciQ validation questions and support, using the offline reader venv."""

import json
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    path = (
        Path(__file__).resolve().parents[1]
        / "artifacts/benchmarks/v1/sciq/data/validation-00000-of-00001.parquet"
    )
    data = pq.read_table(path, columns=["question", "support"]).to_pydict()
    print(json.dumps({"version": pyarrow.__version__, **data}))
