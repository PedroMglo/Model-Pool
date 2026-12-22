"""Separate acquisition from inference. Read no answer columns."""

import json

from check import HERE, digest, require

ROOT = HERE.parent / "artifacts/benchmarks/v1/mmlu"
DESIGN = HERE / "history-design.json"
LOCAL = ROOT / "rows.json"
COLUMNS = [
    "sample_id",
    "subject",
    "question",
    "option_a",
    "option_b",
    "option_c",
    "option_d",
]


def read(design):
    import pyarrow
    import pyarrow.parquet as pq

    data = {}
    for lang, spec in design["files"].items():
        path = ROOT / "data" / spec["file"]
        require(
            path.stat().st_size == spec["size"] and digest(path) == spec["sha256"],
            "Snapshot",
        )
        table = pq.read_table(path, columns=COLUMNS)
        rows = {}
        for item in table.to_pylist():
            if item["subject"] in design["subjects"]:
                key = item["sample_id"]
                require(
                    key not in rows and item["subject"] + "/test/" in key, "Identifier"
                )
                rows[key] = [item[k] for k in COLUMNS[1:]]
        data[lang] = rows
    return {"pyarrow": pyarrow.__version__, "data": data}


if __name__ == "__main__":
    print(
        json.dumps(
            read(json.loads(DESIGN.read_text())), sort_keys=True, allow_nan=False
        )
    )
