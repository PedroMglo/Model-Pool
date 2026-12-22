"""Private, column-limited reader for BEIR CQADupStack. Never open judgments here."""

import json
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    root = (
        Path(__file__).resolve().parents[1]
        / "artifacts/benchmarks/v1/cqa-english/corpus/english"
    )
    data = {"version": pyarrow.__version__}
    for key, column in (("queries", "text"), ("corpus", "title")):
        path = root / key / f"{key}-00000-of-00001.parquet"
        values = pq.read_table(path, columns=["_id", column]).to_pydict()
        data[key] = list(zip(values["_id"], values[column], strict=True))
    print(json.dumps(data))
