"""Private pipe for an audited subset of audio. No path, text or translation."""

import base64
import json
import sys
from pathlib import Path

import pyarrow
import pyarrow.parquet as pq

if __name__ == "__main__":
    (locale,) = sys.argv[1:]
    if locale not in {"pt-PT", "en-US"} or pyarrow.__version__ != "26.0.1":
        raise ValueError("Reader")
    data = Path(__file__).resolve().parents[1] / "artifacts/benchmarks/v1/minds/in"
    source = data / locale / "train-00000-of-00001.parquet"
    table = pq.read_table(source, columns=["audio.bytes"])
    indices = json.load(sys.stdin)
    if len(set(indices)) != 112 or len(indices) != 112:
        raise ValueError("Inventory")
    for idx in indices:
        if type(idx) is not int or not 0 <= idx < len(table):
            raise ValueError("Index")
        raw = table["bytes"][idx].as_py()
        if not (
            raw.startswith(b"RIFF")
            and raw[8:12] == b"WAVE"
            and len(raw) <= 16 * 1024**2
        ):
            raise ValueError("Audio")
        print(base64.b64encode(raw).decode("ascii"))
