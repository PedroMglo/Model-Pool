"""Read the previously acquired sources and project only bilingual text."""

import json
import re
from collections import Counter

import bitext
import eac_alignment as eac
import history_read
from check import HERE, digest, require

DESIGN = HERE / "units-design.json"
LOCAL = history_read.ROOT / "units.json"
CANDIDATE = re.compile(
    r"\d\s*(?:%|(?i:per\s*cent|por\s+cento)|mm|cm|m|km|mg|g|kg|mL|ml|L|ms|s)(?!\w)"
)


def select(rows):
    counts = Counter()
    sides = [Counter(x[i].casefold() for x in rows if x[i]) for i in range(2)]
    keep = []
    for row in rows:
        counts["total"] += 1
        if not all(row):
            reason = "missing"
        elif any(len(x) > 4096 or x.splitlines() != [x] for x in row):
            reason = "length"
        elif any(c[x.casefold()] > 1 for c, x in zip(sides, row, strict=True)):
            reason = "repeated"
        elif not any(CANDIDATE.search(x) for x in row):
            reason = "no_measure"
        else:
            keep.append(row)
            reason = "retained"
        counts[reason] += 1
    return dict(counts), keep


def read():
    import defusedxml
    import pyarrow
    import pyarrow.parquet as pq

    plan = json.loads(DESIGN.read_text())
    snapshot = json.loads(history_read.DESIGN.read_text())
    subjects = set(plan["subjects"])
    for filename in (history_read.DESIGN, HERE / "commerce-design.json"):
        require(
            subjects.isdisjoint(json.loads(filename.read_text())["subjects"]),
            "Prior exposure",
        )
    data = {}
    for lang, spec in snapshot["files"].items():
        path = history_read.ROOT / "data" / spec["file"]
        require(digest(path) == spec["sha256"], "Corpus")
        values = {}
        seen = set()
        for row in pq.read_table(
            path, columns=["sample_id", "subject", "question"]
        ).to_pylist():
            if row["subject"] in subjects:
                key = row["sample_id"]
                require(
                    key not in values and row["subject"] + "/test/" in key,
                    "Duplicate ID",
                )
                seen.add(row["subject"])
                values[key] = " ".join((row["question"] or "").split())
        require(seen == subjects, "Subject")
        data[lang] = values
    samples = {
        "global_mmlu": [
            [data[lang].get(key) for lang in ("en", "pt")]
            for key in sorted(set.union(*(set(x) for x in data.values())))
        ]
    }
    for name in bitext.SOURCES:
        samples[name] = list(zip(*reversed(bitext.read(name)), strict=True))
    earlier, entries = eac.inventory()
    samples["eac"] = [pair for group in entries.values() for pair in group.values()]
    require(list(samples) == plan["sources"], "Sources")
    stats, rows = {}, {}
    for name, group in samples.items():
        stats[name], rows[name] = select(group)
    return {
        "pyarrow": pyarrow.__version__,
        "defusedxml": defusedxml.__version__,
        "global_mmlu": snapshot["files"],
        "bitext": bitext.SOURCES,
        "eac": eac.SHA,
        "design": digest(DESIGN),
        "eac_input": earlier,
        "stats": stats,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(read(), sort_keys=True, allow_nan=False))
