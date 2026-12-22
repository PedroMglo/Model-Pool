"""Separate Arrow process. Compare complete populations, including literal NA."""

import json
import sys
from collections import Counter

import pyarrow as pa
from pyarrow import csv

fields = ["id", "type", "iso_country", "continent", "scheduled_service"]
table = csv.read_csv(
    sys.argv[1],
    read_options=csv.ReadOptions(use_threads=False),
    parse_options=csv.ParseOptions(newlines_in_values=True),
    convert_options=csv.ConvertOptions(
        include_columns=fields,
        column_types={k: pa.string() for k in fields},
        strings_can_be_null=False,
    ),
)
rows = table.to_pylist()
if len(rows) != len({r["id"] for r in rows}) or not all(all(r.values()) for r in rows):
    raise ValueError("Missing or repeated source identity")
filters = [{}] + [
    {k: v}
    for k in ("continent", "type", "scheduled_service")
    for v in sorted({r[k] for r in rows})
]
queries = []
for equals in filters:
    counts = Counter(r["iso_country"] for r in rows if equals.items() <= r.items())
    queries.append({"equals": equals, "counts": dict(counts)})
print(
    json.dumps(
        {"reader": pa.__version__, "entries": len(rows), "queries": queries},
        sort_keys=True,
    )
)
