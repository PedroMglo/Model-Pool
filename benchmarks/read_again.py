"""External one-time preparation for the read-again versus index experiment.

Only fixture clients can write tables. No consumer configuration in the MCP.
"""

import argparse
import asyncio
import json
import time
from pathlib import Path

from benchmarks import complex_databases as db
from benchmarks import complex_sources as inputs
from benchmarks import csv_records, timeline_qualification
from benchmarks.complex_inputs import FRAMES, granted
from benchmarks.cross_source import PROFILES as CROSS_PROFILES
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call, groups
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge_evidence import eligible_text

RECORDS = "read_again_csv_v1"
CAPTIONS = "read_again_ocr_v1"
VISUAL = "read_again_frame_v1"
POLICY = {
    "max_threads": 2,
    "max_seconds": 200,
    "max_mib": 5120,
    "exclude": ["transcribe", "detect_objects"],
}
WINDOWS = {
    "brazil-campaign": [0, 12000],
    "brazil-news": [0, 6000],
    "award-pt": [9000, 21000],
}
PROFILES = {
    table: {
        "queries": [{"modality": "text", "processing": "e5_query_prefix"}],
        "indexed": [{"modality": mod, "processing": "e5_passage_prefix"}],
    }
    for table, mod in ((RECORDS, "structured"), (CAPTIONS, "video"))
}
PROFILES[VISUAL] = CROSS_PROFILES[FRAMES]
DATABASES = {"csv": db.DOCS, "video": db.MEDIA}


def sources(kind, folder, assets):
    if kind == "csv":
        path = folder / inputs.FILES[0]
        expected = json.loads((folder / "inventory.json").read_text())[path.name]
        if inputs.digest(path) != expected:
            raise ValueError("CSV drift")
        return [(path, expected, {})]
    if kind != "video":
        raise ValueError("Unexpected input group")
    result = []
    for key, window in WINDOWS.items():
        path, source = timeline_qualification.source(assets, key)
        result.append((path, source["revision"], {"media_window_ms": window}))
    return result


def reference(index, path, revision, mode):
    return {
        "source_id": f"source-{index}",
        "parent_id": f"source-{index}",
        "revision": revision,
        "modality": mode,
        "provenance": {"format": path.suffix.lower()[1:]},
    }


async def records(session, selected):
    [(path, expected, _)] = selected
    rows, receipt = await csv_records.project(session, path, expected, inputs.COLUMNS)
    if receipt["records"] != len(inputs.MANIFEST.splitlines()) * 7:
        raise ValueError("Unexpected record count")
    result = []
    for n, (index, lines, row) in enumerate(rows):
        source = reference(1, path, expected, "structured")
        source.update(
            segment_id=f"record-{index}",
            locator=f"record={index}&lines={lines[0]}-{lines[1]}",
        )
        result.append(
            {
                "id": f"source-1-{n}",
                "source": source,
                "derivation": "structured_record",
                "text": json.dumps(row, ensure_ascii=False),
                "quality": {"view": "json_record"},
            }
        )
    return result, []


async def observe(session, selected):
    texts = []
    frames = []
    for index, (path, revision, options) in enumerate(selected, 1):
        window = options["media_window_ms"]
        src = reference(index, path, revision, "video")
        with granted(path) as token:
            reply = await checked_call(
                session,
                "observe_media_v1",
                {
                    "source": src,
                    "analysis": {
                        "capabilities": ["analyze_video"],
                        "file_ref": token,
                        "policy": POLICY,
                        "language": "multilingual",
                        "inputs": {
                            "video_sampling": "uniform",
                            "video_seconds": (window[1] - window[0]) // 1000,
                            "video_embeddings": True,
                            **options,
                        },
                    },
                },
            )
        if reply["coverage"].get("truncated"):
            raise ValueError("Truncated source projection")
        for entry in reply["items"]:
            c = entry["candidate"]
            origin = c["source"]
            if (
                origin["revision"] != revision
                or not window[0] <= 1000 * origin["timestamp_start"] < window[1]
            ):
                raise ValueError("Video evidence outside selection")
            if "vector" in entry:
                frames.append(entry)
            elif eligible_text(entry):
                if c["derivation"] != "ocr":
                    raise ValueError("Unexpected non-OCR evidence")
                texts.append(
                    {
                        "id": f"source-{index}-{len(texts)}",
                        "offset": c["start"],
                        **{
                            k: c[k]
                            for k in (
                                "source",
                                "text",
                                "derivation",
                                "model",
                                "model_revision",
                                "quality",
                                "related_ids",
                            )
                            if k in c
                        },
                    }
                )
            elif c.get("text"):
                raise ValueError("Incomplete observation")
    if len({c["source"]["source_id"] for c in texts}) != len(selected):
        raise ValueError("No captions for one selection")
    return texts, frames


async def build(session, kind, selected):
    begin = time.perf_counter()
    segments, frames = await (records if kind == "csv" else observe)(session, selected)
    observed = time.perf_counter()
    entries = []
    rep = None
    for part in groups(segments, 64):
        result = await checked_call(
            session, "chunk_v1", {"segments": part, "size": 480, "overlap": 64}
        )
        if result["empty_segments"]:
            raise ValueError("Missing selected text")
        for batch in groups(result["chunks"], 64):
            req = {"chunks": batch, "policy": POLICY, "language": "multilingual"}
            if rep:
                req["expected_representation"] = rep
            out = await checked_call(session, "embed_chunks_v1", req)
            for original, item in zip(batch, out["items"], strict=True):
                c = item["candidate"]
                if not rep:
                    rep = c["representation"]
                if c["representation"] != rep or any(
                    c[k] != v for k, v in original.items()
                ):
                    raise ValueError("Mixed representations or modified content")
                entries.append(item)
    tables = (
        {RECORDS: entries} if kind == "csv" else {CAPTIONS: entries, VISUAL: frames}
    )
    return tables, {
        "observe_ms": round(1000 * (observed - begin), 3),
        "chunk_and_encode_ms": round(1000 * (time.perf_counter() - observed), 3),
        "tables": {name: len(items) for name, items in tables.items()},
    }


async def prepare(args):
    timing = {}
    async with registered_mcp_session(queue_ms=10000) as session:
        for kind, name in DATABASES.items():
            begin = time.perf_counter()
            files = sources(kind, args.folder, args.assets)
            tables, row = await build(session, kind, files)
            indexed = time.perf_counter()
            db.provision(name, tables, insert=args.create_new_fixture_tables)
            end = time.perf_counter()
            timing[kind] = {
                **row,
                "index_and_verify_ms": round(1000 * (end - indexed), 3),
                "total_ms": round(1000 * (end - begin), 3),
                "created": args.create_new_fixture_tables,
            }
            print(kind, timing[kind], flush=True)
            (args.cache / f"{kind}.json").write_text(
                json.dumps(tables, allow_nan=False)
            )
    return timing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--create-new-fixture-tables", action="store_true")
    args = parser.parse_args()
    args.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with measured(device=args.measure_device) as resources:
        timing = asyncio.run(prepare(args))
    (args.cache / "preparation.json").write_text(
        json.dumps({"timing": timing, "resources": resources}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
