"""D01. Check pinned PDFs, property files and the upstream evaluator offline."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/D01"
RAW = DATA / "raw/bench_data"
INDEX = HERE / "olm-files.json"
SOURCE = "54a96a6fb6a2bd3b297e59869491db4d3625b711"
CODE = "f7cfe4c22098b154c76b6ec950d1c0a464eecf8d"
FILES = [
    "LICENSE",
    "olmocr/repeatdetect.py",
    "olmocr/bench/tests.py",
    "olmocr/bench/table_parsing.py",
    "olmocr/bench/katex/render.py",
    "olmocr/bench/katex/katex.min.css",
    "olmocr/bench/katex/katex.min.js",
    "olmocr/bench/katex/auto-render.min.js",
]


def blob(path):
    raw = path.read_bytes()
    return hashlib.sha1(
        f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False
    ).hexdigest()


def evaluator():
    tree = json.loads((DATA / "tree.json").read_text())
    require(tree["sha"] == CODE and not tree["truncated"], "Code revision")
    hashes = {x["path"]: x["sha"] for x in tree["tree"]}
    result = {}
    for key in FILES:
        path = DATA / "evaluator" / key
        require(blob(path) == hashes[key], "Evaluator drift")
        result[key] = digest(path)
    return result


def inventory():
    verify()
    meta = json.loads((DATA / "metadata.json").read_text())
    require(meta["sha"] == SOURCE and meta["cardData"]["license"] == "odc-by", "Source")
    listed = {x["rfilename"]: x for x in meta["siblings"]}
    files = sorted((RAW / "pdfs").rglob("*.pdf")) + sorted(RAW.glob("*.jsonl"))
    require(
        {str(p.relative_to(RAW.parent)) for p in files}
        == {
            name
            for name in listed
            if name.startswith("bench_data/") and name.endswith((".pdf", ".jsonl"))
        },
        "Missing or unexpected material",
    )
    docs = {}
    groups = {}
    covered = set()
    for path in files:
        spec = listed[str(path.relative_to(RAW.parent))]
        sha = digest(path)
        require(path.stat().st_size == spec["size"], "Size mismatch")
        if "lfs" in spec:
            require(spec["lfs"]["sha256"] == sha, "Content drift")
        else:
            require(blob(path) == spec["blobId"], "Git blob mismatch")
        if path.suffix == ".pdf":
            docs[str(path.relative_to(RAW / "pdfs"))] = sha
            continue
        tests = [
            json.loads(line) for line in path.read_text().splitlines() if line.strip()
        ]
        names = {t["pdf"] for t in tests}
        require(
            all(t["page"] == 1 for t in tests)
            and names <= docs.keys()
            and not names & covered,
            "Page assignment",
        )
        covered.update(names)
        baseline = {t["pdf"] for t in tests if t["type"] == "baseline"}
        groups[path.stem] = {
            "properties_sha256": sha,
            "documents": len(names),
            "properties": dict(sorted(Counter(t["type"] for t in tests).items())),
            "extra_baselines": len(names - baseline),
            "pdf_sha256": sorted(docs[name] for name in names),
        }
    require(
        covered == docs.keys() and len(docs) == 1403 and len(groups) == 7, "D01 count"
    )
    return {
        "lock": LOCK,
        "adapter": digest(Path(__file__)),
        "dataset": "allenai/olmOCR-bench",
        "revision": SOURCE,
        "license": "ODC-BY-1.0",
        "evaluator": "allenai/olmocr",
        "code_revision": CODE,
        "code_sha256": evaluator(),
        "split": "published evaluation only",
        "pdfs": len(docs),
        "distinct": len(set(docs.values())),
        "groups": groups,
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
