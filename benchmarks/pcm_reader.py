"""Only audio bytes from the two locally approved Parquet sources."""

import base64
import sys
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    (locale,) = sys.argv[1:]
    if locale not in ("pt-PT", "en-US") or pyarrow.__version__ != "26.0.1":
        raise ValueError("Unexpected reader")
    root = Path(__file__).resolve().parents[1] / "artifacts/benchmarks/v1/minds/in"
    source = root / locale / "train-00000-of-00001.parquet"
    for batch in pq.ParquetFile(source).iter_batches(
        batch_size=64, columns=["audio.bytes"]
    ):
        for value in batch.column(0).field("bytes"):
            raw = value.as_py()
            if not (0 < len(raw) <= 16 * 1024**2):
                raise ValueError("Recording size")
            print(base64.b64encode(raw).decode("ascii"))
