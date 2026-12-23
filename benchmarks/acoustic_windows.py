"""Measure time-addressable acoustic exemplars. No semantic audio label model."""

import argparse
import asyncio
import hashlib
import io
import json
import random
import statistics
import tempfile
import time
import wave
from pathlib import Path

from benchmarks.acoustic_retrieval import MANIFEST
from benchmarks.crossmodal_images import as_query, record, summarize
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call
from benchmarks.resource_probe import measured
from model_pool_mcp.acoustics import PROCESSING, RATE
from model_pool_mcp.references import grant, revoke

EXTRA = MANIFEST.with_name("esc10-window-files.json")
TABLE = "esc10_public_windows_v1"
ROUTE = {"modality": "audio", "processing": PROCESSING}
PROFILE = {"queries": [ROUTE], "indexed": [ROUTE]}
ORIGIN = 10


def select(base, extra):
    rows = []
    for manifest, folder in ((MANIFEST, base), (EXTRA, extra)):
        data = json.loads(manifest.read_text())
        for item in data["files"]:
            src = folder / item["file"]
            if (
                src.stat().st_size > 500000
                or hashlib.sha256(src.read_bytes()).hexdigest() != item["sha256"]
            ):
                raise ValueError("Unrecognised ESC-10 source")
            rows.append({**item, "path": src, "revision": data["revision"]})
    if len(rows) != 100 or len({r["original_id"] for r in rows}) != 100:
        raise ValueError("Acoustic source leakage")
    for fold in range(1, 6):
        group = sorted((r for r in rows if r["fold"] == fold), key=lambda r: r["file"])
        if len(group) != 20 or len({r["label"] for r in group}) != 10:
            raise ValueError("Unbalanced ESC-10 fold")
        random.Random(2026 + fold).shuffle(group)
        yield fold, group


def montage(path, group):
    # Synthetic boundaries are known from assembly, never human onset labels.
    with wave.open(str(path), "wb") as target:
        target.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for row in group:
            with wave.open(io.BytesIO(row["path"].read_bytes()), "rb") as source:
                if (
                    source.getframerate(),
                    source.getnchannels(),
                    source.getsampwidth(),
                    source.getnframes(),
                ) != (RATE, 1, 2, 5 * RATE):
                    raise ValueError("Expected five seconds of mono PCM")
                target.writeframes(source.readframes(source.getnframes()))
        target.writeframes(bytes(2 * RATE))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_location(item, start, sequence):
    original = item["candidate"]["source"]
    first = ORIGIN + start / 1000
    if original["timestamp_start"] != first or original["timestamp_end"] != first + 5:
        raise ValueError("Window lost its source time")
    if item["candidate"]["id"] in sequence:
        raise ValueError("Acoustic window identity collision")


async def prepare(base, extra, *, batched=False):
    items, queries, costs, labels = [], [], [], {}
    async with registered_mcp_session() as session:
        with tempfile.TemporaryDirectory(prefix="model-pool-acoustic-") as folder:
            directory = Path(folder)
            for fold, group in select(base, extra):
                path = directory / "fold.wav"
                revision = montage(path, group)
                token = grant(path, ttl=600)["file_ref"]
                try:
                    for shift in (0, 1000) if fold > 3 else (0,):
                        for i in range(0, len(group), len(group) if batched else 1):
                            request_start = 5000 * i + shift
                            count = len(group) if batched else 1
                            request = {
                                "source": {
                                    "source_id": f"esc10-fold-{fold}",
                                    "modality": "audio",
                                    "revision": revision,
                                    "timestamp_start": ORIGIN,
                                    "timestamp_end": ORIGIN + 101,
                                },
                                "analysis": {
                                    "capabilities": ["embed_acoustic"],
                                    "file_ref": token,
                                    "inputs": {
                                        "media_window_ms": [
                                            request_start,
                                            request_start + 5000 * count,
                                        ],
                                        **(
                                            {"acoustic_segment_ms": 5000}
                                            if batched
                                            else {}
                                        ),
                                    },
                                },
                            }
                            started = time.perf_counter()
                            out = await checked_call(
                                session, "observe_media_v1", request
                            )
                            costs.append(
                                {
                                    "elapsed_ms": round(
                                        (time.perf_counter() - started) * 1000, 3
                                    ),
                                    "peak_rss_kib": out["execution"][
                                        "peak_tree_rss_kib"
                                    ],
                                }
                            )
                            if len(out["items"]) != count:
                                raise ValueError("Incomplete acoustic projection")
                            for n, item in enumerate(out["items"], i):
                                start = n * 5000 + shift
                                validate_location(item, start, labels)
                                row = group[n]
                                candidate = item["candidate"]
                                key = candidate["id"]
                                labels[key] = row["label"]
                                if fold <= 3:
                                    candidate["source"]["provenance"].update(
                                        dataset="ESC-10",
                                        clip=row["file"],
                                        source_sha256=row["sha256"],
                                        dataset_revision=row["revision"],
                                    )
                                    items.append(item)
                                else:
                                    queries.append(
                                        {
                                            "item": item,
                                            "fold": fold,
                                            "shift_ms": shift,
                                            "case": row["file"],
                                        }
                                    )
                finally:
                    revoke(token)
    return {
        "entries": {TABLE: items},
        "queries": queries,
        "labels": labels,
        "costs": costs,
        "batched": batched,
        "manifest_sha256": [
            hashlib.sha256(path.read_bytes()).hexdigest() for path in (MANIFEST, EXTRA)
        ],
    }


async def evaluate(session, bundle, *, provider):
    rows = []
    index = bundle["entries"][TABLE]
    labels = bundle["labels"]
    for query in bundle["queries"]:
        key = query["item"]["candidate"]["id"]
        gold = [
            item["candidate"]["id"]
            for item in index
            if labels[item["candidate"]["id"]] == labels[key]
        ]
        if len(gold) != 6:
            raise ValueError("Wrong number of relevant exemplars")
        vector = as_query(query["item"])
        if provider:
            request = {
                "provider_id": TABLE,
                "search": {"strategy": "dense", "vector": vector},
            }
        else:
            request = {
                "collections": [
                    {
                        "id": "texture",
                        "query": vector,
                        "vector_profile": PROFILE,
                        "items": index,
                    }
                ]
            }
        request["limit"] = 3
        start = time.perf_counter()
        out = await checked_call(session, "knowledge_v1", request)
        arm = "aligned" if not query["shift_ms"] else "shift_1s"
        row = record(
            arm,
            "none",
            query["case"],
            gold,
            3,
            out["hits"],
            (time.perf_counter() - start) * 1000,
        )
        row["ranked"] = [h["candidate"]["id"] for h in out["hits"]]
        rows.append(row)
    return rows


def report(bundle, rows):
    costs = bundle["costs"]
    return {
        "manifests": bundle["manifest_sha256"],
        "folds": {"index": [1, 2, 3], "query": [4, 5]},
        "label_count": 10,
        "segments": len(bundle["labels"]),
        "calls": len(costs),
        "batched": bundle["batched"],
        "audio_ms": len(bundle["labels"]) * 5000,
        "observation_ms": round(sum(c["elapsed_ms"] for c in costs), 3),
        "observation_p50_ms": statistics.median(c["elapsed_ms"] for c in costs),
        "observation_peak_rss_kib": max(c["peak_rss_kib"] for c in costs),
        "representation": bundle["entries"][TABLE][0]["candidate"]["representation"],
        "summary": summarize(rows),
        "resources": bundle.get("resources"),
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--extra", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--batched", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        bundle = await prepare(args.base, args.extra, batched=args.batched)
        async with registered_mcp_session() as session:
            rows = await evaluate(session, bundle, provider=False)
    bundle.update(resources=resources, reference=rows)
    args.bundle.write_text(json.dumps(bundle, allow_nan=False))
    args.output.write_text(
        json.dumps(report(bundle, rows), allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    asyncio.run(main())
