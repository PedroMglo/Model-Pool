"""Measure signature, CLIP and explicit ordinal fusion on recompressed copies."""

import argparse
import json
import statistics
import time
from pathlib import Path

from benchmarks.crossmodal_images import (
    IMAGE,
    TABLE,
    as_query,
    assets,
    observe,
    record,
    summarize,
    transcode,
)
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import KnowledgeRequest

SIGN = {"modality": "image", "processing": "exif_grayscale_lanczos_9x8_horizontal"}


def collection(name, route, query, images):
    return {
        "id": name,
        "query": as_query(query),
        "items": images,
        "vector_profile": {"queries": [route], "indexed": [route]},
    }


def signatures(folder, bundle):
    photos = [
        r
        for r in bundle["entries"][TABLE]
        if r["candidate"]["source"]["modality"] == "image"
    ]
    copies = bundle["probes"]
    timings = []
    originals, queries = [], []
    sources = assets(folder, held_out=bundle.get("held_out", False))
    for (_, source, raw, _), original, probe in zip(
        sources, photos, copies, strict=True
    ):
        if source != original["candidate"]["source"]:
            raise ValueError("COCO fixture and index differ")
        for payload, row, target in (
            (raw, original, originals),
            (transcode(raw), probe["item"], queries),
        ):
            from hashlib import sha256

            expected = row["candidate"]
            if sha256(payload).hexdigest() != expected["source"]["revision"]:
                raise ValueError("Transcode changed, rebuild with this FFmpeg")
            out, stats = observe(
                expected["source"], "image_signature", "en", "jpg", payload
            )
            if out["status"] != "ok" or len(out["items"]) != 1:
                raise RuntimeError("Image signature failed")
            timings.append(stats)
            item = out["items"][0]
            key = expected["id"]
            if item["candidate"]["id"] != key:
                raise ValueError(
                    "Signature and embedding refer to different observations"
                )
            expected_signs = (
                bundle["truth"][key]["difference"]
                if target is originals
                else probe["difference"]
            )
            if [x * 8 for x in item["vector"]] != expected_signs:
                raise ValueError("In-process and supervised signatures differ")
            target.append(item)
    rows = []
    for signature, probe in zip(queries, copies, strict=True):
        key = probe["original"]
        cheap = collection("differences", SIGN, signature, originals)
        shared = collection("semantic", IMAGE, probe["item"], photos)
        for label, inputs in (
            ("signature", [cheap]),
            ("clip", [shared]),
            ("rrf", [shared, cheap]),
        ):
            started = time.perf_counter()
            result = compose(
                KnowledgeRequest(
                    fusion="independent_rankings", collections=inputs, limit=3
                ),
                ProviderRegistry(),
            )
            latency = (time.perf_counter() - started) * 1000
            rows.append(record(label, "none", key, [key], 3, result["hits"], latency))
            if label == "rrf":
                first = result["hits"][0]
                if (
                    "representation" in first["candidate"]
                    or len({r["model"] for r in first["source_ranks"]}) != 2
                ):
                    raise RuntimeError("Lost per-route provenance")
    return {
        "representation": originals[0]["candidate"]["representation"],
        "calls": len(timings),
        "p50_ms": statistics.median(s["elapsed_ms"] for s in timings),
        "peak_tree_rss_kib": max(s["peak_tree_rss_kib"] for s in timings),
        "summary": summarize(rows),
        "held_out": bundle.get("held_out", False),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        result = signatures(args.folder, json.loads(args.bundle.read_text()))
    args.output.write_text(
        json.dumps({**result, "resources": resources}, allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
