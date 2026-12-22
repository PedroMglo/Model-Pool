"""D03. Reconcile source hashes and question counts without loading answer columns."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/D03"
READER = DATA.parent / "Q05/reader/bin/python"
REVISION = "2ff6aa9237fc777b6627dc57a486e9225ac5fb86"
DOCUMENTS = "d73f0dc0be7e0a2ff6a403d5fe65fcd96461f384"
INDEX = HERE / "mmlong-files.json"
TABLE = DATA / "raw/data/train-00000-of-00001.parquet"


def objects():
    verify()
    meta = json.loads((DATA / "metadata.json").read_text())
    require(
        meta["sha"] == REVISION and meta["id"] == "yubo2333/MMLongBench-Doc", "Source"
    )
    entries = {
        f["rfilename"]: f
        for f in meta["siblings"]
        if f["rfilename"].endswith((".pdf", ".parquet"))
    }
    files = sorted((DATA / "raw/documents").glob("*.pdf")) + [TABLE]
    require(
        {str(p.relative_to(DATA / "raw")) for p in files} == entries.keys(), "Inventory"
    )
    tree = json.loads((DATA / "tree.json").read_text())
    require(tree["sha"] == DOCUMENTS and not tree["truncated"], "PDF revision")
    originals = {
        f["path"].removeprefix("data/"): f
        for f in tree["tree"]
        if f["path"].startswith("data/documents/") and f["path"].endswith(".pdf")
    }
    require(
        set(originals) == set(entries) - {str(TABLE.relative_to(DATA / "raw"))},
        "PDF identifiers",
    )
    by_hash = {}
    for path in files:
        spec = entries[str(path.relative_to(DATA / "raw"))]
        key = digest(path)
        raw = path.read_bytes()
        blob = hashlib.sha1(
            f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False
        ).hexdigest()
        if path.suffix == ".pdf":
            original = originals[str(path.relative_to(DATA / "raw"))]
            require(
                len(raw) == original["size"] and blob == original["sha"], "Original PDF"
            )
            by_hash.setdefault(key, []).append(path)
        # One LFS pointer repeats an existing PDF hash with another object's size.
        if len(raw) != spec["size"]:
            require(
                spec["blobId"] == "3dfdd0ed3d3de668d39e6ca95929193e5831160b",
                "Size drift",
            )
        if "lfs" in spec:
            require(key == spec["lfs"]["sha256"], "Object")
        else:
            require(blob == spec["blobId"], "Git blob")
    require(
        len(by_hash) == 133 and sum(map(len, by_hash.values())) == 135, "Content groups"
    )
    return by_hash


def questions():
    import pyarrow as pa
    import pyarrow.parquet as pq

    docs = {path.name for group in objects().values() for path in group}
    rows = pq.read_table(TABLE, columns=["doc_id", "question"]).to_pylist()
    require(
        len(rows) == 1091 and {r["doc_id"] for r in rows} == docs, "Question inventory"
    )
    counts = {}
    for item in rows:
        key = item["question"]
        require(key.strip(), "Empty")
        counts.setdefault(key, []).append(item["doc_id"])
    return {
        "pyarrow": pa.__version__,
        "questions": len(rows),
        "unique_questions": len(counts),
        "repeated_across_pdfs": sum(len(set(group)) > 1 for group in counts.values()),
        "longest": max(map(len, counts)),
    }


def inventory():
    files = objects()
    raw = subprocess.run(
        [str(READER), str(Path(__file__).resolve()), "questions"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return {
        "lock": LOCK,
        "dataset": "yubo2333/MMLongBench-Doc",
        "revision": REVISION,
        "license": "CC BY-NC-SA 4.0, data sheet section F. Noncommercial research only.",
        "adapter": digest(Path(__file__)),
        "table_sha256": digest(TABLE),
        "split": "entire published table, evaluation only",
        "documents": sum(map(len, files.values())),
        "unique_pdfs": len(files),
        "document_revision": DOCUMENTS,
        "multiplicity": {k: len(v) for k, v in files.items() if len(v) > 1},
        "above_inline_limit": sum(
            path.stat().st_size > 16 * 1024**2
            for group in files.values()
            for path in group
        ),
        "pdf_sha256": sorted(files),
        **json.loads(raw.stdout),
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1:] == ["questions"], "Selector")
        print(json.dumps(questions()))
    else:
        print(json.dumps(inventory(), indent=2))
