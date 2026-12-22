"""M01. Review metadata separately, without downloading audio or scoring text."""

import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/M01"
SAMPLE = HERE.parent / "artifacts/falar/sample.json"
REV = "2a48bad7c7a2248fbb38fdaddceb55a0c0f20d56"
EXPECTED = {"dev": 7337, "test": 16376}


def sources():
    verify()
    meta = json.loads((DATA / "metadata.json").read_text())
    require(
        meta["sha"] == REV
        and meta["id"] == "inesc-id/FalAR"
        and meta["cardData"]["license"] == "cc-by-4.0",
        "Dataset",
    )
    rows = {}
    for entry in meta["siblings"]:
        key = entry["rfilename"]
        if re.fullmatch(r"data/(dev|test)-\d{5}-of-\d{5}\.parquet", key):
            require(
                entry["size"] == entry["lfs"]["size"] and 0 < entry["size"] < 600000000,
                "File",
            )
            rows[key] = {"size": entry["size"], "sha256": entry["lfs"]["sha256"]}
    require(len(rows) == 35, "Missing files")
    return rows


def chunk(key, start, end, online):
    name = f"{Path(key).stem}.{start}-{end}"
    path = DATA / name
    require(0 <= start < end and end - start <= 500000, "Unexpected range")
    if online and not path.exists():
        url = f"https://huggingface.co/datasets/inesc-id/FalAR/resolve/{REV}/{key}"
        data = subprocess.check_output(
            [
                "curl",
                "-fsSL",
                "--retry",
                "3",
                "--max-time",
                "60",
                "--range",
                f"{start}-{end - 1}",
                "--max-filesize",
                str(end - start),
                url,
            ]
        )
        require(len(data) == end - start, "Partial response")
        with path.open("xb") as stream:
            stream.write(data)
    require(path.stat().st_size == end - start, "Length")
    return path


def inspect(job):
    import pyarrow.parquet as pq

    key, size, online = job
    trailer = chunk(key, size - 8, size, online)
    tail = trailer.read_bytes()
    require(tail[4:] == b"PAR1", "Parquet trailer")
    offset = size - 8 - int.from_bytes(tail[:4], "little")
    footer = chunk(key, offset, size, online)
    meta = pq.read_metadata(footer)
    chunks = {trailer.name: digest(trailer), footer.name: digest(footer)}

    def start(column):
        return column.dictionary_page_offset or column.data_page_offset

    with tempfile.TemporaryFile(dir=DATA) as f:
        f.seek(offset)
        f.write(footer.read_bytes())
        pos = 0
        for i in range(meta.num_row_groups):
            rg = meta.row_group(i)
            first = rg.column(1)
            require(
                first.path_in_schema == "wav.bytes"
                and rg.column(0).path_in_schema == "ID",
                "Schema",
            )
            end = start(first)
            part = chunk(key, pos, end, online)
            chunks[part.name] = digest(part)
            f.seek(pos)
            f.write(part.read_bytes())
            pos = start(rg.column(3))
            require(
                rg.column(3).path_in_schema == "speaker_id"
                and pos >= end + first.total_compressed_size,
                "Column offsets",
            )
        if pos < offset:
            part = chunk(key, pos, offset, online)
            chunks[part.name] = digest(part)
            f.seek(pos)
            f.write(part.read_bytes())
        f.seek(0)
        table = pq.ParquetFile(f).read(columns=["ID", "speaker_id", "duration", "date"])
        require(table.num_rows == meta.num_rows, "Metadata rows")
        return chunks, table.to_pylist()


def groups(rows, seen, selected=None):
    links = {}

    def root(x):
        while x != links.setdefault(x, x):
            links[x] = links[links[x]]
            x = links[x]
        return x

    pairs = []
    for r in rows:
        require(
            re.fullmatch(r"\d+_\d+_\d+_\d+_\d+", r["ID"])
            and r["speaker_id"] is not None
            and r["speaker_id"].is_integer(),
            "Unclassified",
        )
        speaker = ("s", int(r["speaker_id"]))
        recording = ("r", r["ID"].rsplit("_", 2)[0])
        links[root(speaker)] = root(recording)
        pairs.append((speaker, recording))
    speakers = {pairs[i][0] for i in seen}
    recordings = {pairs[i][1] for i in seen}
    connected = {root(s) for s in speakers}
    reasons = Counter()
    for i, (speaker, recording) in enumerate(pairs):
        if i in seen:
            reasons["studied"] += 1
        elif speaker in speakers:
            reasons["same_speaker"] += 1
        elif recording in recordings:
            reasons["same_recording"] += 1
        elif root(speaker) in connected:
            reasons["linked"] += 1
        elif not 0 < rows[i]["duration"] <= 300:
            reasons["duration"] += 1
        else:
            reasons["candidate"] += 1
            if selected is not None:
                selected[i] = root(speaker)
    return {
        "rows": len(rows),
        "speakers": len({s for s, _ in pairs}),
        "recordings": len({r for _, r in pairs}),
        "components": len({root(s) for s, _ in pairs}),
        "studied_speakers": len(speakers),
        "studied_recordings": len(recordings),
        "reasons": dict(reasons),
    }


def run(online, selection=None):
    files = sources()
    sample = json.loads(SAMPLE.read_text())
    require(sample["revision"] == REV, "Prior revision")
    records = {k: [] for k in EXPECTED}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for key, (chunks, rows) in zip(
            sorted(files),
            pool.map(inspect, [(k, files[k]["size"], online) for k in sorted(files)]),
            strict=True,
        ):
            for i, row in enumerate(rows):
                row.update(source=key, index=i)
            records[Path(key).name.split("-")[0]].extend(rows)
            files[key]["metadata_ranges"] = chunks
    joined = []
    seen = set()
    results = {}
    for split, rows in records.items():
        require(len(rows) == EXPECTED[split], "Split")
        subset = {r["index"] for r in sample["records"] if r["split"] == split}
        require(
            len(subset) == 12
            and all(
                abs(rows[r["index"]]["duration"] - r["seconds"]) < 0.001
                for r in sample["records"]
                if r["split"] == split
            ),
            "Prior sample",
        )
        results[split] = groups(rows, subset)
        seen.update(len(joined) + i for i in subset)
        joined.extend(rows)
    chosen = {}
    results["combined"] = groups(joined, seen, chosen)
    components = {}
    for i, group in chosen.items():
        row = joined[i]
        split = Path(row["source"]).name.split("-")[0]
        components.setdefault(group, set()).add(split)
        if selection is not None:
            selection.append((row, group))
    for split in EXPECTED:
        results[split]["after_joint_screen"] = sum(
            Path(joined[i]["source"]).name.startswith(split + "-") for i in chosen
        )
    results["combined"]["candidate_components"] = len(components)
    results["combined"]["shared_components"] = sum(
        len(v) > 1 for v in components.values()
    )
    require(results["combined"]["studied_speakers"] == sample["speakers"], "Speakers")
    return {
        "protocol": LOCK,
        "revision": REV,
        "adapter": digest(Path(__file__)),
        "prior": digest(SAMPLE),
        "license": "CC-BY-4.0",
        "source": "inesc-id/FalAR",
        "scope": "dev and test metadata only. Published full hashes, locally hashed ranges. Recording proxy is first three ID fields.",
        "files": files,
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1:] == ["--fetch-metadata"]), indent=2))
