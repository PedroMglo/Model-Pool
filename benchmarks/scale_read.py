"""Restrict the transfer trial to unseen topics and previously unused lines."""

import json
from collections import Counter

import units_read as old
from check import HERE, digest, require

DESIGN = HERE / "scale-design.json"
LOCAL = old.LOCAL.with_name("scale.json")


def read():
    import pyarrow
    import pyarrow.parquet as pq

    def read_json(path):
        return json.loads(path.read_text())

    spec = read_json(old.history_read.DESIGN)
    prior = set()
    designs = [old.history_read.DESIGN, HERE / "commerce-design.json", old.DESIGN]
    for path in designs:
        prior.update(read_json(path)["subjects"])
    require(
        digest(old.LOCAL) == read_json(HERE / "units-plan.json")["input"],
        "Prior corpus",
    )
    known = {
        q.casefold()
        for pairs in read_json(old.LOCAL)["rows"].values()
        for pair in pairs
        for q in pair
    }
    tables = {}
    for lang, f in spec["files"].items():
        path = old.history_read.ROOT / "data" / f["file"]
        require(digest(path) == f["sha256"], "File")
        data = {}
        for row in pq.read_table(
            path, columns=["sample_id", "subject", "question"]
        ).to_pylist():
            key, subject = row["sample_id"], row["subject"]
            title = " ".join((row["question"] or "").split())
            require(subject + "/test/" in key and key not in data, "ID")
            if subject in prior:
                known.add(title.casefold())
            else:
                data[key] = title
        tables[lang] = data
    keys = sorted(set(tables["en"]) | set(tables["pt"]))
    subjects = Counter(x.split("/")[0] for x in keys)
    pairs = [[tables[lang].get(key) for lang in ("en", "pt")] for key in keys]
    candidates = [
        row for row in pairs if not any((q or "").casefold() in known for q in row)
    ]
    stats, rows = old.select(candidates)
    retained = Counter(
        k.split("/")[0] for k, p in zip(keys, pairs, strict=True) if p in rows
    )
    return {
        "design": digest(DESIGN),
        "pyarrow": pyarrow.__version__,
        "global_mmlu": spec["files"],
        "excluded": sorted(prior),
        "subjects": subjects,
        "overlap": len(pairs) - len(candidates),
        "stats": stats,
        "retained": retained,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(read(), sort_keys=True, allow_nan=False))
