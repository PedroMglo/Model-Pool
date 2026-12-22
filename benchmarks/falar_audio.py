"""Prepare M01 inputs from the approved test split, keeping targets separate."""

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require
from falar_inventory import DATA, run

INDEX = HERE / "falar-files.json"
INPUTS = HERE / "falar-inputs.json"


def prepare(targets=False):
    import pyarrow.parquet as pq

    selected = []
    meta = run(False, selected)
    require(meta == json.loads(INDEX.read_text()), "Inventory")
    grouped = defaultdict(list)
    components = {}
    for row, group in selected:
        components.setdefault(group, len(components))
        grouped[row["source"]].append((row, components[group]))
    samples = {}
    references = {}
    folder = DATA / "clips"
    if not targets:
        folder.mkdir(exist_ok=True)
    for key in sorted(grouped):
        require(key.startswith("data/test-"), "Evaluation split")
        path = DATA / "raw" / key
        with path.open("rb") as stream:
            require(
                path.stat().st_size == meta["files"][key]["size"]
                and hashlib.file_digest(stream, "sha256").hexdigest()
                == meta["files"][key]["sha256"],
                "Shard",
            )
        reader = pq.ParquetFile(path)
        offset = 0
        for i in range(reader.num_row_groups):
            end = offset + reader.metadata.row_group(i).num_rows
            subset = [
                (row, g) for row, g in grouped[key] if offset <= row["index"] < end
            ]
            if subset:
                table = reader.read_row_group(
                    i, columns=["ID", "wrd" if targets else "wav"]
                )
                for row, g in subset:
                    j = row["index"] - offset
                    require(table.column("ID")[j].as_py() == row["ID"], "Coordinates")
                    code = hashlib.sha256(f"{key}:{row['index']}".encode()).hexdigest()
                    if targets:
                        references[code] = table.column("wrd")[j].as_py()
                        continue
                    audio = table.column("wav")[j].as_py()["bytes"]
                    require(
                        audio[:4] == b"RIFF" and audio[8:12] == b"WAVE", "Audio format"
                    )
                    dest = folder / f"{code}.wav"
                    if not dest.exists():
                        with dest.open("xb") as f:
                            f.write(audio)
                    sha = hashlib.sha256(audio).hexdigest()
                    require(digest(dest) == sha, "Clip")
                    samples[code] = {
                        "sha256": sha,
                        "component": g,
                        "duration": row["duration"],
                    }
            offset = end
    if targets:
        require(
            set(references) == set(json.loads(INPUTS.read_text())["samples"]), "Pairing"
        )
        return references
    require(
        len(samples) == len(selected) == len({s["sha256"] for s in samples.values()}),
        "Duplicates",
    )
    return {
        "protocol": LOCK,
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "files": sorted(grouped),
        "samples": samples,
    }


if __name__ == "__main__":
    require(not sys.argv[1:], "Unexpected argument")
    print(json.dumps(prepare(), indent=2, allow_nan=False))
