"""Audit one CoIR task. All input is inert text, never loaded as Python code."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/R04"
READER = DATA.parent / "Q05/reader/bin/python"
INDEX = HERE / "code-contest-files.json"
SOURCE = HERE / "retrieval-files.json"
META = DATA / "contest-metadata.json"
TASK = "codetrans-contest"
FILES = {
    "queries": "queries/queries-00000-of-00001.parquet",
    "corpus": "corpus/corpus-00000-of-00001.parquet",
    "labels": "data/test-00000-of-00001.parquet",
}


def load(role):
    proc = subprocess.run(
        [str(READER), str(Path(__file__).resolve()), role],
        text=True,
        capture_output=True,
        check=True,
        timeout=60,
    )
    return json.loads(proc.stdout)


def export(role):
    from pyarrow.parquet import read_table

    path = DATA / "contest" / FILES[role]
    if role == "labels":
        require((DATA / "contest-trial/seal.json").is_file(), "Predictions not sealed")
        return read_table(path, columns=["query-id", "corpus-id", "score"]).to_pylist()
    rows = read_table(
        path, columns=["_id", "partition", "text", "language"]
    ).to_pylist()
    require(
        all(r["language"] == ("Python" if role == "queries" else "C++") for r in rows),
        "Language",
    )
    require(len(rows) == 1008 and len({r["_id"] for r in rows}) == 1008, "Population")
    require(sum(r["partition"] == "test" for r in rows) == 221, "Split")
    return {
        r["_id"]: r["text"]
        for r in rows
        if role == "corpus" or r["partition"] == "test"
    }


def hashes():
    verify()
    meta = json.loads(META.read_text())
    source = json.loads(SOURCE.read_text())["R04"]["tasks"][TASK]
    require(
        meta["id"] == "CoIR-Retrieval/" + TASK
        and meta["sha"] == source["revision"]
        and not meta["gated"]
        and not meta["private"],
        "Source revision",
    )
    entries = {r["rfilename"]: r for r in meta["siblings"]}
    result = {}
    for name in [*FILES.values(), "README.md"]:
        item = entries[name]
        path = DATA / "contest" / name
        require(path.stat().st_size == item["size"], "Length")
        result[name] = digest(path)
        if "lfs" in item:
            require(item["lfs"]["sha256"] == result[name], "Digest")
        else:
            raw = path.read_bytes()
            require(
                hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
                == item["blobId"],
                "Blob",
            )
    return result


def inventory():
    files = hashes()
    sizes = {}
    for role in ("queries", "corpus"):
        values = list(export(role).values())
        require(all(v.strip() for v in values), "Blank text")
        sizes[role] = {
            "n": len(values),
            "distinct": len(set(values)),
            "max_chars": max(map(len, values)),
        }
    return {
        "protocol": LOCK,
        "source": digest(SOURCE),
        "task": TASK,
        "metadata": digest(META),
        "adapter": digest(Path(__file__)),
        "files": files,
        "sizes": sizes,
        "original_license": "CC-BY-SA-4.0",
        "derivative_license_field": None,
        "origin": "https://aclanthology.org/2023.findings-emnlp.337.pdf#page=16",
        "mapping": "https://aclanthology.org/2025.acl-long.1072.pdf#page=16",
        "restriction": "Local research only. No execution, generation or redistribution of snippets.",
    }


if __name__ == "__main__":
    require(len(sys.argv) <= 2, "Role")
    if len(sys.argv) == 2 and sys.argv[1] in FILES:
        print(json.dumps(export(sys.argv[1])))
    else:
        require(sys.argv[1:] in ([], ["inventory"]), "Unknown role")
        print(json.dumps(inventory(), indent=2))
