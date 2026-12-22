"""Private MInDS-14 column reader, deliberately never decoding audio."""

import json
import sys
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    locale, field = sys.argv[1:]
    if locale not in ("pt-PT", "en-US") or field not in (
        "transcription",
        "intent_class",
    ):
        raise ValueError("Column")
    root = Path(__file__).resolve().parents[1] / "artifacts/benchmarks/v1/minds/in"
    table = pq.read_table(
        root / locale / "train-00000-of-00001.parquet", columns=[field]
    )
    print(json.dumps([pyarrow.__version__, table.to_pydict()[field]]))
